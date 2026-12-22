"""Find short linear refutations. The integer kernel checks every returned step."""

from . import integer_kernel as kernel


def proof(rows, steps, last):
    """Keep only the derivations that contributed to the contradiction."""
    needed = {last}
    for index in range(last, len(rows)-1, -1):
        if index in needed:
            needed.update(steps[index-len(rows)][:2])
    ids = {i: i for i in range(len(rows))}
    result = []
    for index, (i, j, variable) in enumerate(steps, len(rows)):
        if index in needed:
            ids[index] = len(ids)
            result.append([ids[i], ids[j], variable])
    return result


def choose_atom(clauses):
    # Favor frequent literals in short clauses, especially if both
    # polarities occur. Use the atom number to break ties.
    scores = {}
    for clause in clauses:
        weight = 1 << max(0, 12-len(clause))
        for lit in clause:
            scores[lit] = scores.get(lit, 0)+weight
    if not scores:
        raise kernel.Unsupported("incomplete set of arithmetic conflicts")

    def score(atom):
        return (1+scores.get(atom, 0))*(1+scores.get(-atom, 0)), -atom

    return max(map(abs, scores), key=score)


def compact(literals, steps):
    """Renumber an arithmetic contradiction using only the input bounds it cites."""
    n = len(literals)
    used = sorted({i for step in steps for i in step[:2] if i < n})
    ids = {i: j for j, i in enumerate(used)}
    proof = []
    for k, (a, b, var) in enumerate(steps):
        ids[n+k] = len(used)+k
        proof.append([ids[a], ids[b], var])
    return [[literals[i] for i in used], proof]


def solve_cases(problem, budget, *, use_bounds=True):
    """Find one consistent branch, or justify the rejection of every branch."""
    clauses = list(map(frozenset, problem.clauses))
    indices = {c: i for i, c in enumerate(clauses)}
    conflicts, steps, learned = {}, {}, []

    def add(clause, table, reason):
        if clause not in indices:
            if len(clauses) >= kernel.MAX_ROWS:
                raise kernel.Unsupported("too many learned clauses")
            indices[clause] = len(clauses)
            table[len(clauses)] = reason
            clauses.append(clause)
        return indices[clause]

    def combine(i, j, pivot):
        left, right = clauses[i], clauses[j]
        budget.use(1+len(left)+len(right))
        return add((left-{pivot}) | (right-{-pivot}), steps, (i, j, pivot))

    def arithmetic(fixed, complete):
        literals = sorted((i for i in fixed if abs(i) in problem.bounds), key=abs)
        rows = [problem.bounds[i] if i > 0 else kernel.opposite(problem.bounds[-i]) for i in literals]
        trail = [] if complete else None
        trace = derive(rows, budget, trail=trail)
        if trace is not None:
            item = compact(literals, trace)
        elif not complete:
            return None
        else:
            values = back_substitute(trail, budget)
            if values is None:
                values = recover(rows, budget, 0)
            if values is not None:
                return (values, fixed)
            item = [literals, split_range(rows, budget, 0)]
        index = add(frozenset(-lit for lit in item[0]), conflicts, item)
        learned.append(index)
        return index

    def case(fixed, depth, pending):
        if depth > kernel.MAX_DEPTH:
            raise kernel.Unsupported("case split depth exceeded")
        reasons, conflict = [], None
        while conflict is None:
            start = len(fixed)
            remaining = {}
            for i, clause in pending.items():
                budget.use(1+len(clause))
                if not clause.isdisjoint(fixed):
                    continue
                rest = frozenset(lit for lit in clause if -lit not in fixed)
                if not rest:
                    conflict = i
                    break
                if len(rest) == 1:
                    lit, = rest
                    fixed.add(lit)
                    reasons.append((lit, i))
                else:
                    remaining[i] = rest
            if conflict is not None:
                break
            if start != len(fixed):
                pending = remaining
                continue
            if use_bounds:
                conflict = arithmetic(fixed, not remaining)
                if isinstance(conflict, tuple):
                    return conflict
                if conflict is not None:
                    break
            pivot = choose_atom(remaining.values())
            first = len(learned)
            yes = case(fixed | {pivot}, depth+1, remaining)
            if isinstance(yes, tuple):
                return yes
            if -pivot not in clauses[yes]:
                conflict = yes
            else:
                other = remaining.copy()
                for i in learned[first:]:
                    other[i] = clauses[i]
                no = case(fixed | {-pivot}, depth+1, other)
                if isinstance(no, tuple):
                    return no
                conflict = combine(no, yes, pivot) if pivot in clauses[no] else no
        for lit, reason in reversed(reasons):
            if -lit in clauses[conflict]:
                conflict = combine(reason, conflict, lit)
        if conflict in steps:
            learned.append(conflict)
        return conflict

    # Each case returns either an assignment or the index of a clause
    # that rules out that case. Resolution removes assumptions in reverse
    # order. Arithmetic contributes only previously justified exclusions.
    last = case(set(), 0, dict(enumerate(clauses)))
    if isinstance(last, tuple):
        return None, last
    if clauses[last]:
        raise kernel.Unsupported("could not close the resolution proof")
    if not use_bounds:
        # The supplied Boolean clauses already include the arithmetic
        # conflicts. Keep their original numbering.
        trace = proof(problem.clauses, list(steps.values()), last)
        return {"steps": ["resolve", *trace]}, None
    # The checker numbers all arithmetic conflicts before any resolution steps.
    needed = {0, last}
    for k in reversed(steps):
        if k in needed:
            needed.update(steps[k][:2])
    chosen = sorted(i for i in needed if i < len(problem.clauses))
    ids = {i: j for j, i in enumerate(chosen)}
    theory = []
    for k in conflicts:
        if k in needed:
            ids[k] = len(ids)
            theory.append(conflicts[k])
    trace = ["resolve"]
    for k, (i, j, pivot) in steps.items():
        if k in needed:
            ids[k] = len(ids)
            trace.append([ids[i], ids[j], pivot])
    return {"clauses": chosen, "conflicts": theory, "steps": trace}, None


def resolution(problem, budget):
    doc, _ = solve_cases(problem, budget, use_bounds=False)
    return doc["steps"]


def tighten(work, steps, budget):
    """Use known bounds to isolate one variable at a time.

    Narrowing to a machine word introduces a hidden quotient, often
    fixed by the ranges of earlier instructions. Each new bound carries
    an ordinary elimination proof. No estimate is an assumption.
    """
    bounds, coupled = {}, []
    for i, row in enumerate(work):
        terms = [(k, c) for k, c in row.items() if k]
        if len(terms) != 1:
            coupled.append((i, terms))
            continue
        key = terms[0]
        if key not in bounds or row.get(0, 0) > work[bounds[key]].get(0, 0):
            bounds[key] = i

    for _ in range(16):
        improved = False
        for i, terms in coupled:
            budget.use(1+len(terms))
            partners = {}
            missing = []
            minimum = work[i].get(0, 0)
            for k, c in terms:
                index = bounds.get((k, -1 if c > 0 else 1))
                if index is None:
                    missing.append(k)
                else:
                    delta = abs(c)*work[index].get(0, 0)
                    partners[k] = (index, delta)
                    minimum += delta
            if len(missing) > 1:
                continue
            for k, c in terms:
                if missing and k != missing[0]:
                    continue
                key = (k, 1 if c > 0 else -1)
                projected = minimum - (partners[k][1] if k in partners else 0)
                if key in bounds and projected <= abs(c)*work[bounds[key]].get(0, 0):
                    continue
                source = i
                for variable, (other, _) in partners.items():
                    if variable == k:
                        continue
                    if len(work) >= kernel.MAX_ROWS:
                        return list(bounds.values())
                    budget.use(1+len(work[source]))
                    row = kernel.eliminate(work[source], work[other], variable)
                    steps.append((source, other, variable))
                    source = len(work)
                    work.append(row)
                bounds[key] = source
                improved = True
                other = bounds.get((k, -key[1]))
                if other is not None and work[source].get(0, 0) + work[other].get(0, 0) > 0:
                    return list(bounds.values())
        if not improved:
            break
    return list(bounds.values())


def substitution(rows, best, columns, *, equations):
    # A lower and upper bound with the same endpoint fix one variable.
    # Contradictory endpoints can also be combined directly.
    for var in sorted(columns):
        lo, hi = best.get(((var, -1),)), best.get(((var, 1),))
        if lo is not None and hi is not None and rows[lo].get(0, 0) >= -rows[hi].get(0, 0):
            return var, lo, hi
    if equations:
        # On a second attempt, use x = 5*q to substitute for x before
        # projecting q. Removing q first could lose the divisibility fact.
        for key, i in best.items():
            j = best.get(tuple((v, -c) for v, c in key))
            if j is None or rows[i].get(0, 0)+rows[j].get(0, 0) != 0:
                continue
            for var, c in key:
                if abs(c) == 1:
                    return (var, i, j) if c < 0 else (var, j, i)
    return None


def derive(rows, budget, *, trail=None, learned=None):
    """Fourier-Motzkin elimination with integer rounding and duplicate removal."""
    work = list(rows)
    steps = []
    active = list(range(len(rows)))
    if learned is not None:
        extra = tighten(work, steps, budget)
        active.extend(i for i in extra if i >= len(rows))
        learned.extend(work[i] for i in extra)
    while active:
        budget.use(sum(1+len(work[i]) for i in active))
        # Among equal left sides, keep only the tightest bound.
        best = {}
        for i in active:
            key = tuple(sorted((k, v) for k, v in work[i].items() if k))
            if key and (key not in best or work[i].get(0, 0) > work[best[key]].get(0, 0)):
                best[key] = i
        active = list(best.values())
        columns = {}
        for i in active:
            for k, v in work[i].items():
                if k:
                    columns.setdefault(k, ([], []))[v > 0].append(i)
        if not columns:
            break

        def cost(k):
            lo, hi = columns[k]
            # Projecting a column with unit lower (or upper) bounds is exact.
            exact = all(work[i][k] == -1 for i in lo) or all(work[i][k] == 1 for i in hi)
            return not exact, len(lo)*len(hi), k

        fixed = substitution(work, best, columns, equations=learned is not None)
        if fixed is not None:
            variable, lower, upper = fixed
            low, high = columns[variable]
            # The two equal bounds suffice. Each substitution still
            # carries an ordinary elimination step for the checker.
            pairs = [(lower, j) for j in high] + [(i, upper) for i in low if i != lower]
        else:
            variable = min(columns, key=cost)
            low, high = columns[variable]
            if len(low)*len(high)+len(work) > kernel.MAX_ROWS:
                return None
            pairs = [(i, j) for i in low for j in high]
        if trail is not None:
            trail.append((variable, [work[i] for i in low+high]))
        active = [i for i in active if variable not in work[i]]
        for i, j in pairs:
            budget.use(1+len(work[i])+len(work[j]))
            row = kernel.eliminate(work[i], work[j], variable)
            if not row or len(row) == 1 and row.get(0, 0) < 0:
                continue
            if len(work) >= kernel.MAX_ROWS:
                return None
            steps.append((i, j, variable))
            active.append(len(work))
            work.append(row)
            if kernel.impossible(row):
                return proof(rows, steps, len(work)-1)
    return None


def partition(learned, depth):
    """Bisect a short interval when projection lost an integer constraint."""
    low, high = {}, {}
    for row in learned:
        terms = [(k, c) for k, c in row.items() if k]
        if len(terms) == 1:
            k, c = terms[0]
            bound = row.get(0, 0)
            if c == -1:
                low[k] = max(low.get(k, bound), bound)
            elif c == 1:
                high[k] = min(high.get(k, -bound), -bound)
    choices = [(high[k]-low[k], k) for k in low.keys() & high.keys() if 0 < high[k]-low[k] < 4096]
    if not choices or depth >= kernel.MAX_DEPTH:
        return None
    _, variable = min(choices)
    return variable, (low[variable]+high[variable])//2


def split_range(rows, budget, depth):
    # The bounds guide search only. The kernel checks both sides.
    learned = []
    result = derive(rows, budget, learned=learned)
    if result is not None:
        return result
    choice = partition(learned, depth)
    if choice is None:
        raise kernel.Unsupported("no linear refutation found")
    variable, pivot = choice
    cut = {variable: 1, 0: -pivot}
    result = ["cut", variable, pivot]
    for case in (cut, kernel.opposite(cut)):
        branch = rows+[case]
        steps = derive(branch, budget)
        result.append(steps if steps is not None else split_range(branch, budget, depth+1))
    return result


def refutation(problem, budget, fixed=None, depth=0):
    if depth > kernel.MAX_DEPTH:
        raise kernel.Unsupported("case split depth exceeded")
    state = problem.propagate(set() if fixed is None else fixed, budget)
    if state is None:
        return []
    fixed, rows, pending = state
    steps = derive(rows, budget)
    if steps is not None:
        return steps
    if not pending:
        return split_range(rows, budget, depth)
    clause = min(pending, key=len)
    atom = abs(next((i for i in clause if abs(i) in problem.bounds), clause[0]))
    return [atom, refutation(problem, budget, fixed | {atom}, depth+1),
            refutation(problem, budget, fixed | {-atom}, depth+1)]


def assignments(problem, budget, fixed=None, depth=0, *, with_atoms=False):
    """Suggest integer values by back-substitution. Check them at the call site."""
    if depth > kernel.MAX_DEPTH:
        raise kernel.Unsupported("too many cases while looking for a witness")
    state = problem.propagate(set() if fixed is None else fixed, budget)
    if state is None:
        return
    fixed, rows, pending = state
    trail = []
    if derive(rows, budget, trail=trail) is not None:
        return
    if pending:
        atom = abs(min(pending, key=len)[0])
        yield from assignments(problem, budget, fixed | {atom}, depth+1, with_atoms=with_atoms)
        yield from assignments(problem, budget, fixed | {-atom}, depth+1, with_atoms=with_atoms)
        return

    chosen = back_substitute(trail, budget)
    if chosen is None:
        # An early projection may have lost a divisibility constraint.
        # Retry with derived bounds and equalities. A disagreement can
        # also be confined to the very top of a machine word's range.
        chosen = recover(rows, budget, depth)
    if chosen is not None:
        yield (chosen, fixed) if with_atoms else chosen


def recover(rows, budget, depth):
    """An integer solution can lie strictly between both projected endpoints."""
    trail, learned = [], []
    if derive(rows, budget, trail=trail, learned=learned) is not None:
        return None
    chosen = back_substitute(trail, budget) or back_substitute(trail, budget, upper=True)
    if chosen is not None:
        return chosen
    choice = partition(learned, depth)
    if choice is not None:
        key, pivot = choice
        cut = {key: 1, 0: -pivot}
        for side in (cut, kernel.opposite(cut)):
            chosen = recover(rows+[side], budget, depth+1)
            if chosen is not None:
                return chosen
    return None


def back_substitute(trail, budget, *, upper=False):
    """Pick an integer in each recovered interval, if possible."""
    chosen = {0: 1}
    for variable, group in reversed(trail):
        low = high = None
        for row in group:
            budget.use(1+len(row))
            weight = row[variable]
            other = sum(c*chosen.get(i, 0) for i, c in row.items() if i != variable)
            if weight < 0:
                limit = -(other // weight)
                low = limit if low is None else max(low, limit)
            else:
                limit = -other // weight
                high = limit if high is None else min(high, limit)
        if high is not None and low is not None and low > high:
            return
        if upper and high is not None:
            number = high
        elif low is not None and low > 0:
            number = low
        else:
            number = min(0, high) if high is not None else 0
        chosen[variable] = kernel.number(number)
    return chosen


def evidence(nodes, budget):
    """Propose a witness or a refutation. Neither is a verification result."""
    problem = kernel.Problem(nodes)
    if problem.propagate(set(), budget) is None:
        return {"refutation": []}
    # A single flipped bit often distinguishes a real contract from a
    # tautology. Checking it is cheaper than splitting the whole word.
    if len(problem.symbols) <= 32:
        for change in range(-1, len(problem.symbols)):
            budget.use(len(nodes))
            values = [(j == change) if nodes[i][0] == "Bool" else int(j == change)
                      for j, i in enumerate(problem.symbols)]
            if kernel.matches(nodes, values):
                return {"witness": values}
    for numbers, atoms in assignments(problem, budget, with_atoms=True):
        # Auxiliaries for divisions and conditionals can be interleaved with
        # the original inputs. Only the latter belong in the certificate.
        values = [numbers.get(key, 0) if nodes[i][0] == "Int" else key in atoms
                  for i, key in problem.symbols.items()]
        budget.use(len(nodes))
        if kernel.matches(nodes, values):
            return {"witness": values}
    # Running out of candidate assignments is never evidence of impossibility.
    return {"refutation": refutation(problem, budget)}
