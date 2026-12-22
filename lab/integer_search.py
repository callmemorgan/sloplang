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


def derive(rows, budget):
    """Fourier-Motzkin elimination with integer rounding and duplicate removal."""
    work = list(rows)
    steps = []
    active = list(range(len(rows)))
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

        for variable in sorted(columns):
            low, high = columns[variable]
            lower = best.get(((variable, -1),))
            upper = best.get(((variable, 1),))
            if (lower is not None and upper is not None and
                    work[lower].get(0, 0) >= -work[upper].get(0, 0)):
                # Substitute a fixed integer into each remaining bound.
                # The two unit bounds suffice, so avoid all other pairs.
                pairs = [(lower, j) for j in high] + [(i, upper) for i in low if i != lower]
                break
        else:
            variable = min(columns, key=cost)
            low, high = columns[variable]
            if len(low)*len(high)+len(work) > kernel.MAX_ROWS:
                return None
            pairs = [(i, j) for i in low for j in high]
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


def split_range(rows, budget, depth):
    # Projection can lose a divisibility constraint. When that happens,
    # try bisecting a small bounded integer interval. The bounds guide
    # search only. The kernel checks the full two-way split.
    low, high = {}, {}
    for row in rows:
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
        raise kernel.Unsupported("no linear refutation found")
    _, variable = min(choices)
    pivot = (low[variable]+high[variable])//2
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
