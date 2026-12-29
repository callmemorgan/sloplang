"""Suggest finite instances and complete input values without a solver dependency.

Only the range checker may turn these suggestions into proofs. In particular
a model of a few instances is never enough to justify a universal claim.
"""

from . import integer_kernel as kernel, integer_search, range_instances, range_kernel


QUICK = 600_000  # steps for each cheap search
EXAMPLE = 2_500_000  # and for a tiny example
SMALL = 1  # the largest number in one
MAX_COUNTEREXAMPLES = 8  # per nested range body, across different outer indices


def cell_bounds(ground):
    """Match a universal cell bound to reads of that array."""
    reads = {}
    for i, node in enumerate(ground.nodes):
        if node[0] == "read":
            reads.setdefault(node[1], []).append((node[2], i))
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
            for index, cell in reads.get(term[1], ()):
                ground.budget.use()
                if (q, index) not in ground.seen:
                    yield q, index, cell


def product_bounds(ground):
    """Use the declared cell ranges before bounding products of two reads."""
    # A relaxed product can violate its claimed bound even if the
    # suggested factors are zero. Do not wait for a bad cell value to
    # show which universally quantified range to instantiate.
    used = False
    for q, index, _ in cell_bounds(ground):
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


def values_for(ground, pairs, *, focused=False):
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
        proof, assignment = integer_search.solve_cases(problem, ground.budget, focused=focused)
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
        try:
            terms = adjust_product(lowered, problem, values, ground.budget)
        except kernel.Unsupported:
            # The claim may have nothing to do with the product. These values
            # can still show which instance is missing.
            terms = problem.relaxed(lowered, values, integers)
            if ground.fixed is not None or terms[-1] is not True:
                raise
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


def same_places(ground, sums, first):
    """Pairs of reads at one index, written as i and 0+i or as a+(i-a). No search is needed to see that these agree."""
    for i in range(len(sums), len(ground.nodes)):
        op, *args = ground.nodes[i]
        total = {i: 1}
        if op == "int":
            total = {None: args[0]} if args[0] else {}
        elif op in ("+", "-"):
            total = dict(sums[args[0]])
            for term, n in sums[args[1]].items():
                total[term] = total.get(term, 0) + (n if op == "+" else -n)
            total = {term: n for term, n in total.items() if n}
            ground.budget.use(1+len(total))
        sums.append(total)
        if op == "read" and (j := first.setdefault((args[0], frozenset(sums[args[1]].items())), i)) != i:
            yield j, i


def at_reads(ground, value, test, by_array):
    """Try the index of an existing read before extending a recurrence to the next cell."""
    reads = []
    for node in reversed(ground.nodes[:ground.root]):
        if node[0] != "read":
            continue
        address = ground.nodes[node[2]]
        if address[0] != "+" or ground.nodes[address[1]][0] != "Int":
            continue
        pos = address[2]
        reads.append(pos)
        for q in reversed(by_array.get(node[1], ())):
            if value(q) is True and (q, pos) not in ground.seen and test([q, pos]):
                return [q, pos]
    # Settle element bounds before looking at unrelated ranges.
    # A negative cell can otherwise send the search down an unrelated
    # chain of i, i+1, i+2, ... in a loop invariant.
    for q, pos, cell in cell_bounds(ground):
        if value(q) is True and value(cell) and test([q, pos]):
            return [q, pos]
    # Slop reads a slice at start+i. Only use i with a plain base.
    # In (start+offset)+i, a window can quantify the full address.
    for pos in dict.fromkeys(reads):
        for q in reversed(ground.claims):
            if (value(q) is True and (q, pos) not in ground.seen
                    and ground.source[ground.claims[q][0]][0] == "=>"):
                if test([q, pos]):
                    return [q, pos]


def attempts(budget, *tries, last):
    """Try searches with a limit and a small part of the budget each, and the last one with all that is left."""
    for limit, attempt in tries:
        limit = min(limit, budget.remaining // 4)
        part = kernel.Budget(limit)
        try:
            found = attempt(part)
        except kernel.Unsupported:
            found = None
        budget.use(limit-max(0, part.remaining))
        if found is not None:
            return found
    return last(budget)


def search(nodes, budget, *, values=None, hints=(), count_span=0, focused=False):
    """Try to refute the question, or its negation for a fixed assignment."""
    def plain(budget):
        return refine(range_kernel.Ground(nodes, budget, values=values, count_span=count_span), hints, focused=focused)

    def eager(budget):
        # A range that fails at some index usually contradicts what the
        # others say there.
        proof, _ = refine(range_kernel.Ground(nodes, budget), eager=True, focused=True)
        return None if proof is None else (proof, None)

    if not focused or values is not None or count_span or not any(n[0] == "forall" for n in nodes):
        return plain(budget)
    return attempts(budget, (QUICK, plain), (QUICK, eager), last=plain)


def small_inputs(nodes, budget):
    """Propose tiny lengths and numbers. They may not fit, and finding none proves nothing."""
    ground = range_kernel.Ground(nodes, budget)
    put = ground.put
    for i, term in enumerate(list(ground.nodes)):
        if term[0] == "Int":
            ground.rules.extend((put(">=", i, put("int", 0)), put("<=", i, put("int", SMALL))))
    proof, candidate = values_for(ground, [], focused=True)
    if proof is not None:
        return None
    # With every number known, only the contents of arrays are left to find.
    terms, _ = candidate
    known = {key: terms[i] for key, i in ground.ids.items() if key[0] == "Int"}
    order = range_kernel.inputs(nodes)
    fixed = kernel.Question(("int", known.get(n, 0)) if n[0] == "Int" else n for n in nodes)
    proof, candidate = refine(range_kernel.Ground(fixed, budget), focused=True)
    if proof is not None:
        return None
    rest = dict(zip(range_kernel.inputs(fixed), candidate[0], strict=True))
    return [known.get(key, 0) if key[0] == "Int" else rest[key] for key in order], candidate[1]


def matches_at(ground, index, before, value):
    """Use a counterexample index for facts reading the same slice there."""
    arrays = set()
    for node in ground.nodes[index:]:
        if node[0] == "read":
            place = ground.nodes[node[2]]
            if place[0] == "+" and place[2] == index:
                arrays.add(node[1])
    if not arrays:
        return
    for q in before:
        if value(q) is True and any(array in arrays and pos == ("bound", 0)
                                    for array, _, pos in range_instances.relative_reads(ground, ground.claims[q][0])):
            ground.instance([q, index])


def refine(ground, hints=(), *, eager=False, focused=False):
    values, nodes = ground.fixed, ground.source
    # Ground terms are append-only. Normalize each address just once and
    # retain the pairs needed to exclude inconsistent assignments.
    required, sums, first = set(), [], {}
    across = len({n[1] for n in nodes if n[0] in ("read", "array")}) > 1
    reads_at_entry = any(n[0] == "read" for n in ground.nodes)
    # When an inner range depends on an outer index, prefer choose()'s
    # model-based deduplication. Reusing an offset in another scope can
    # otherwise start the same counterexample search over and over.
    align = values is None and not any(n[0] == "bound" and n[1] for n in nodes)
    prefer_reads = values is None and reads_at_entry and (align or across or any(n[0] == "*" for n in nodes))
    by_array = range_instances.read_index(ground) if align and reads_at_entry else {}
    # A comparison of two windows can read one at i and the other at
    # i-start. Follow these offsets only from a fresh counterexample.
    shifted = any(n[0] == "-" and nodes[n[1]] == ("bound", 0) and nodes[n[2]][0] == "Int" for n in nodes)
    offsets = []
    failures = {}
    while True:
        reads = sum(n[0] == "read" for n in ground.nodes)
        # For a few computed addresses, keeping their alias rules can
        # avoid searching through impossible independent cell values.
        keep_pairs = reads <= 4 and any(n[0] == "*" for n in ground.nodes)
        sparse = values is None and reads >= 2 and not keep_pairs
        pairs = None
        if sparse:
            if focused or align:
                required.update(same_places(ground, sums, first))
            pairs = [list(pair) for pair in sorted(required)]
        try:
            proof, candidate = values_for(ground, pairs, focused=focused)
        except kernel.Unsupported:
            if pairs is None or not any(n[0] == "*" for n in ground.nodes):
                raise
            # No value fits a product as long as two reads of one cell can differ. Compare all reads.
            sparse, pairs = False, None
            proof, candidate = values_for(ground, None, focused=focused)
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

        test = range_instances.trials(ground, useful)
        action = range_instances.at_failure(ground, value, test, shifted, offsets) if align else None
        if action is None and prefer_reads:
            action = at_reads(ground, value, test, by_array)
        if action is None:
            action = range_instances.choose(ground, value, test, hints, retry=values is not None)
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
        before = list(ground.claims)
        if len(action) == 1:
            body, scope = ground.claims[action[0]]
            if scope:
                failures[body] = failures.get(body, 0)+1
                if failures[body] > MAX_COUNTEREXAMPLES:
                    raise kernel.Unsupported("search limit reached for repeated nested range counterexamples")
        ground.instance(action)
        if len(action) == 1 and values is None and not eager:
            index = ground.fresh[action[0]]
            if align:
                offsets.extend(reversed([pos for _, pos in range_instances.positions(ground, index+1)]))
            if align and shifted and reads_at_entry and across:
                range_instances.copies(ground, index, before, value)
            elif across and not reads_at_entry:
                matches_at(ground, index, before, value)
        if eager:
            if len(action) > 1:
                return None, None  # The first instances were not enough.
            index = ground.fresh[action[0]]
            for q in before:
                if q != action[0] and value(q) is True:
                    ground.instance([q, index])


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


def evidence(nodes, budget, *, focused=False):
    """Propose a refutation or a witness.

    A focused search looks at the claim first, and tries tiny examples and
    several short searches before a long one. Contents that a loop writes need that.
    """
    if any(n[0] == "prefix" for n in nodes):
        return count_evidence(nodes, budget)
    def tiny(budget):
        candidate = small_inputs(nodes, budget)
        if candidate is not None:
            proof, _ = search(nodes, budget, values=candidate[0], hints=candidate[1], focused=focused)
            return {"witness": proof}

    def full(budget):
        return complete(nodes, budget, focused=focused)

    return attempts(budget, (QUICK, full), (EXAMPLE, tiny), last=full) if focused and any(n[0] == "forall" for n in nodes) else full(budget)


def complete(nodes, budget, *, focused=False):
    doc, candidate = search(nodes, budget, focused=focused)
    if candidate is None:
        return {"refutation": doc}
    args, indices = candidate
    # Prove the *original* quantified question for these complete inputs
    # by ruling out its negation. Sampled cells only helped choose inputs.
    try:
        proof, _ = search(nodes, budget, values=args, hints=indices, focused=focused)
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
                proof, _ = search(nodes, budget, values=uniform, hints=indices, focused=focused)
                break
            except kernel.Unsupported:
                continue
        else:
            raise
    return {"witness": proof}
