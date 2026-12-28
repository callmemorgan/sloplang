"""Find short linear refutations. The integer kernel checks every returned step."""

from . import integer_kernel as kernel, division_kernel, product_kernel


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


LEAVES = "int", "bool", "Int", "Bool"
SHALLOW = 8  # Up to this many splits, look at the claim first and check all bounds together.


def choose_atom(clauses, *, lazy=False):
    # Favor frequent literals in short clauses. In a delayed conjunction
    # one negative literal suffices to disprove it. Prefer the busiest
    # polarity's atom and try false first to avoid expanding every child.
    scores = {}
    for clause in clauses:
        weight = 1 << max(0, 12-len(clause))
        for lit in clause:
            scores[lit] = scores.get(lit, 0)+weight
    if not scores:
        raise kernel.Unsupported("incomplete set of arithmetic conflicts")

    def score(atom):
        positive, negative = scores.get(atom, 0), scores.get(-atom, 0)
        if lazy:
            return max(positive, negative), -atom
        return (1+positive)*(1+negative), -atom

    atom = max(map(abs, scores), key=score)
    return -atom if lazy else atom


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


class SearchProblem(division_kernel.Problem):
    """Delay definitions until a branch uses them. The checker rebuilds all of them."""

    def __init__(self, nodes, budget=None):
        self.delayed = set()
        self.implications = {}
        self.definitions = {}
        self.results = []  # one for each node that is not a leaf, in order
        self.nodes = nodes
        super().__init__(nodes, budget if budget is not None else kernel.Budget())
        for atom, row in self.bounds.items():
            for var in row:
                if var in self.definitions:
                    for sign in (atom, -atom):
                        self.implications.setdefault(sign, []).extend(self.definitions[var])

    def from_claim(self):
        """Count the steps from the claim, which a question states last, to each clause that it can use."""
        nodes = self.nodes
        at, terms = len(nodes)-1, dict(zip((i for i, n in enumerate(nodes) if n[0] not in LEAVES), self.results))
        if nodes[at][0] == "and" and len(nodes[at]) > 1:
            at = nodes[at][1]  # The other parts are rules for reads and ranges.
        while nodes[at][0] == "and" and len(nodes[at]) > 1:
            at = nodes[at][-1]
        distance, level, step = {}, [terms[at]] if type(terms.get(at)) is int else [], 0
        seen = set(level)
        while level:
            found = []
            for literal in level:
                for i in self.implications.get(literal, ()):
                    if i not in distance:
                        distance[i] = step
                        found += self.clauses[i]
            level = [x for x in dict.fromkeys(found) if x not in seen]
            seen.update(level)
            step += 1
        return distance

    def both(self, args):
        before = len(self.clauses)
        gate = super().both(args)
        end = len(self.clauses)
        if before != end:
            # A true conjunction needs all its children. A false one
            # needs the single clause with their negations.
            self.implications[gate] = list(range(before, end-1))
            self.implications[-gate] = [end-1]
            self.delayed.update(range(before, end))
        return gate

    def operation(self, op, args):
        variables, start = self.variables, len(self.clauses)
        result = super().operation(op, args)
        # Delay only a single variable's definition. The quotient,
        # remainder and product of a variable division share clauses.
        if self.variables == variables+1:
            self.definitions[self.variables] = range(start, len(self.clauses))
            self.delayed.update(self.definitions[self.variables])
        self.results.append(result)
        return result

    def relaxed(self, nodes, witness, integers):
        """Values of all terms if each product keeps the value that the search gave it, even a wrong one."""
        witness, results, values = iter(witness), iter(self.results), []
        for op, *args in nodes:
            if op in ("int", "bool"):
                value, = args
            elif op in ("Int", "Bool"):
                value = next(witness)
            else:
                form = next(results)
                if op in ("*", "div", "mod", "quot"):
                    value = sum(n*integers.get(k, 0) if k else n for k, n in form.items())
                else:
                    value = kernel.operation_value(op, [values[i] for i in args])
            values.append(value)
        return values


def cycle_proof(parent, start):
    """Sum a cycle of inequalities. Start at zero, if present, to avoid eliminating it."""
    cycle = [start]
    while parent[cycle[-1]][0] != start:
        cycle.append(parent[cycle[-1]][0])
    if 0 in cycle:
        n = cycle.index(0)
        cycle = cycle[n:]+cycle[:n]
    literals = [parent[k][1] for k in cycle]
    steps = []
    source = 0
    for j, k in enumerate(cycle[1:], 1):
        steps.append([source, j, k])
        source = len(cycle)+len(steps)-1
    return [literals, steps]


def differences(state, problem, added, budget):
    """Propagate new bounds y <= x + c. A negative cycle proves a conflict."""
    graph, distance, parent = (part.copy() for part in state)
    pending = []
    for lit in sorted(added, key=abs):
        row = problem.bounds.get(abs(lit))
        if row is None:
            continue
        budget.use(1+len(row))
        x = y = 0
        for k, c in row.items():
            if not k:
                continue
            if c == 1 and not y:
                y = k
            elif c == -1 and not x:
                x = k
            else:
                break
        else:
            cap = -row.get(0, 0)
            if lit < 0:
                x, y, cap = y, x, -cap-1
            edge = (x, y, cap, lit)
            graph[x] = (*graph.get(x, ()), edge)
            pending.append(edge)
    while pending:
        budget.use()
        x, y, cap, lit = pending.pop()
        value = distance.get(x, 0)+cap
        if distance.get(y, 0) <= value:
            continue
        distance[y] = value
        parent[y] = x, lit
        vertex = x
        while vertex in parent and vertex != y:
            budget.use()
            vertex = parent[vertex][0]
        if vertex == y:
            return None, cycle_proof(parent, y)
        pending.extend(graph.get(y, ()))
    return (graph, distance, parent), None


def ordered_bounds(problem):
    """Adjacent cuts of the same linear form imply each other in one direction."""
    families = {}
    for atom, row in problem.bounds.items():
        key = tuple(sorted((i, c) for i, c in row.items() if i))
        if key[0][1] < 0:
            key = tuple((i, -c) for i, c in key)
            atom, row = -atom, kernel.opposite(row)
        families.setdefault(key, []).append((-row.get(0, 0), atom))
    for key, members in families.items():
        members.sort()
        for (lo, a), (hi, b) in zip(members, members[1:]):
            if lo < hi:
                yield [[a, -b], [[0, 1, key[0][0]]]]


def choice_limits(problem, indices, combine):
    """Derive that a choice between two numbers lies between them.

    Otherwise a sum of choices takes one case for each combination.
    """
    def atom(row):
        return problem.predicates.get(tuple(sorted(row.items())))

    for var, (test, *arms) in problem.choices.items():
        if any(arm.keys() - {0} for arm in arms):
            continue
        a, b = (arm.get(0, 0) for arm in arms)
        if a == b:
            continue
        for sign in (1, -1):
            # Both arms bound the choice. The weaker bound holds for either.
            first, second = (atom(kernel.normalize({k: n for k, n in ((0, -sign*value), (var, sign)) if n})) for value in (a, b))
            if first is None or second is None:
                continue
            weak, strong, guard = (first, second, test) if sign*a > sign*b else (second, first, -test)
            steps = [indices.get(frozenset(clause)) for clause in ((-guard, weak), (guard, strong), (-strong, weak))]
            if None not in steps:
                yield weak, combine(combine(steps[1], steps[2], strong), steps[0], guard)


def solve_cases(problem, budget, *, use_bounds=True, focused=False):
    """Find one consistent branch, or justify the rejection of every branch.

    A focused search starts with what the claim says, and compares all bounds
    after each of the first few splits. That suits a claim that few of the
    facts are about.
    """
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

    def learn(item):
        index = add(frozenset(-lit for lit in item[0]), conflicts, item)
        learned.append(index)
        return index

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
        return learn(item)

    limits = []
    lazy = use_bounds and isinstance(problem, SearchProblem)
    distance = problem.from_claim() if lazy and focused else {}
    triggers = {a: items.copy() for a, items in problem.implications.items()} if lazy else {}

    def case(fixed, depth, pending, previous, state):
        if depth > kernel.MAX_DEPTH:
            raise kernel.Unsupported("case split depth exceeded")
        reasons, conflict = [], None
        queue = list(pending.items())
        if lazy:
            queue.extend((i, clauses[i]) for lit in sorted(fixed-previous) for i in triggers.get(lit, ()))
        while conflict is None:
            start = len(fixed)
            remaining = {}
            # Append new definitions to this queue so that a chain of
            # unit clauses can propagate in one pass.
            for i, clause in queue:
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
                    if lazy:
                        queue.extend((j, clauses[j]) for j in triggers.get(lit, ()))
                else:
                    remaining[i] = rest
            if conflict is not None:
                break
            if start != len(fixed):
                queue = list(remaining.items())
                continue
            if lazy and remaining:
                state, item = differences(state, problem, fixed-previous, budget)
                if item is not None:
                    conflict = learn(item)
                    break
                if focused and depth <= SHALLOW and (conflict := arithmetic(fixed, False)) is not None:
                    break  # The mandatory facts may already clash. No split changes them.
            elif use_bounds:
                conflict = arithmetic(fixed, not remaining)
                if isinstance(conflict, tuple):
                    return conflict
                if conflict is not None:
                    break
            nearest = remaining
            if focused and lazy and depth <= SHALLOW:
                # Look at what the claim says before anything unrelated to it.
                first = min((distance.get(i, len(clauses)) for i in remaining), default=0)
                nearest = {i: c for i, c in remaining.items() if distance.get(i, len(clauses)) == first}
            pivot = choose_atom(nearest.values(), lazy=lazy)
            first = len(learned)
            yes = case(fixed | {pivot}, depth+1, remaining, fixed, state)
            if isinstance(yes, tuple):
                return yes
            if -pivot not in clauses[yes]:
                conflict = yes
            else:
                other = remaining.copy()
                for i in learned[first:]:
                    other[i] = clauses[i]
                no = case(fixed | {-pivot}, depth+1, other, fixed, state)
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
    if use_bounds:
        for item in ordered_bounds(problem):
            budget.use(3)
            index = add(frozenset(-lit for lit in item[0]), conflicts, item)
            if lazy:
                for literal in item[0]:
                    triggers.setdefault(literal, []).append(index)
    if lazy and focused:
        for literal, index in choice_limits(problem, indices, combine):
            # This follows from the definition, so there is no need to look at that.
            triggers.pop(literal, None)
            limits.append(index)
    pending = {i: clause for i, clause in enumerate(clauses)
               if not lazy or i < len(problem.clauses) and i not in problem.delayed or i in limits}
    last = case(set(), 0, pending, set(), ({}, {}, {}))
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
    # Keep the index of live inequalities between projections. Only the
    # rows mentioning the eliminated variable have to leave it. Rebuilding
    # every column after each step was quadratic even on independent bounds.
    best, columns, lefts = {}, {}, {}

    def insert(i):
        row = work[i]
        budget.use(1+len(row))
        key = tuple(sorted((k, v) for k, v in row.items() if k))
        other = best.get(key)
        if not key or other is not None and row.get(0, 0) <= work[other].get(0, 0):
            return
        best[key] = i
        lefts[i] = key
        for k, v in key:
            side = columns.setdefault(k, ({}, {}))[v > 0]
            if other is not None:
                del side[other]
            side[i] = None

    for i in range(len(rows)):
        insert(i)
    if learned is not None:
        extra = tighten(work, steps, budget)
        for i in extra:
            if i >= len(rows):
                insert(i)
        learned.extend(work[i] for i in extra)
    while columns:
        budget.use(len(columns))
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
            trail.append((variable, [work[i] for i in (*low, *high)]))
        for i in (*low, *high):
            key = lefts.pop(i)
            del best[key]
            for k, v in key:
                column = columns[k]
                del column[v > 0][i]
                if not column[0] and not column[1]:
                    del columns[k]
        for i, j in pairs:
            budget.use(1+len(work[i])+len(work[j]))
            row = kernel.eliminate(work[i], work[j], variable)
            if not row or len(row) == 1 and row.get(0, 0) < 0:
                continue
            if len(work) >= kernel.MAX_ROWS:
                return None
            steps.append((i, j, variable))
            work.append(row)
            insert(len(work)-1)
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
    # Instruction proofs have many intermediate sign and division
    # branches. Repeating elimination with product bounds at every
    # split can exhaust the budget before the signs are fixed.
    wait_for_signs = pending and isinstance(problem, division_kernel.InstructionProblem)
    if not wait_for_signs and isinstance(problem, product_kernel.Problem):
        extra = problem.ordered_products(rows, budget)
        if extra:
            ordered = derive(rows+extra, budget)
            if ordered is not None:
                return ["ordered", ordered]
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
    if not pending and isinstance(problem, product_kernel.Problem):
        rows = rows + problem.ordered_products(rows, budget)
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


def complete_factors(values, fixed, orders, budget):
    """Try moving other inputs when a factor forces a bound like first <= last."""
    initial = len(fixed)
    for _ in range(min(4, len(orders))):
        budget.use(len(orders))
        before = len(fixed)
        for lo, gap, hi in orders:
            if values[lo]+gap <= values[hi]:
                continue
            if lo in fixed and hi not in fixed:
                values[hi] = values[lo]+gap
                fixed.add(hi)
            elif hi in fixed and lo not in fixed:
                values[lo] = values[hi]-gap
                fixed.add(lo)
        if len(fixed) == before:
            break
    return len(fixed) > initial


def product_inputs(nodes, problem, rows, budget):
    """Try real factors near their bounds when a relaxed product is misleading."""
    from itertools import product
    from math import isqrt

    # A variable can share a numeric id with a Boolean atom. Only use
    # integer inputs, in the same order as the original witness.
    indices = {var: j for j, (i, var) in enumerate(problem.symbols.items()) if nodes[i][0] == "Int"}
    zero = [False if nodes[i][0] == "Bool" else 0 for i in problem.symbols]
    low, high, orders = {}, {}, []
    for row in rows:
        budget.use(1+len(row))
        if len(row) - (0 in row) == 2:
            if relation := product_kernel.order(row):
                start, gap, end = relation
                if start in indices and end in indices:
                    orders.append((indices[start], gap, indices[end]))
        elif len(row) - (0 in row) == 1:
            x = next(key for key in row if key)
            a, c = row[x], row.get(0, 0)
            if a < 0:
                n = -(c//a)
                low[x] = max(low.get(x, n), n)
            else:
                n = -c//a
                high[x] = min(high.get(x, n), n)
    base = zero.copy()
    for x, j in indices.items():
        base[j] = low.get(x, 0) if low.get(x, 0) > 0 else min(high.get(x, 0), 0)

    # A signed word is often an input on one arm and that same input
    # minus a word modulus on the other. Try both sides of the sign
    # change. These are hints only. Check the original expression below.
    aliases, cuts = {}, {}
    for result, (_, first, second) in getattr(problem, "choices", {}).items():
        budget.use()
        if len(first) == 1 and len(second) == 2:
            x, = first
            if x in indices and first[x] == second.get(x) == 1 and second.get(0, 0) < 0:
                aliases[result] = x
                cuts[x] = -second[0]//2

    def choices(x):
        left, right = low.get(x), high.get(x)
        hints = [0, 1, -1, 2, -2, 3, -3]
        if right is not None:
            hints[:0] = [isqrt(max(0, right))+1, right]
        if left is not None:
            hints[:0] = [left]
        # A strictness error in a saturation guard can be invisible at
        # the exact limit. Try the nearest representable value inside it.
        if right is not None:
            hints.append(right-1)
        if left is not None:
            hints.append(left+1)
        if x in cuts:
            hints.extend((cuts[x]-1, cuts[x], cuts[x]+1))
        return [n for n in dict.fromkeys(hints)
                if (left is None or n >= left) and (right is None or n <= right)]

    attempts = 0
    for pair in problem.products:
        factors = (aliases.get(x, x) for x in pair)
        variables = [x for x in dict.fromkeys(factors) if x in indices]
        for sample in product(*(choices(x) for x in variables)):
            if attempts >= 512:
                return
            attempts += 1
            budget.use(len(nodes))
            values = base.copy()
            for x, n in zip(variables, sample, strict=True):
                values[indices[x]] = n
            if kernel.matches(nodes, values):
                return values
            # Completion only suggests a witness. Evaluate the original
            # expression with the actual products before accepting it.
            if orders and complete_factors(values, {indices[x] for x in variables}, orders, budget):
                budget.use(len(nodes))
                if kernel.matches(nodes, values):
                    return values


def adjust_factors(nodes, problem, values, numbers, budget):
    """Try one real factor near the product requested by a linear solution."""
    indices = {var: j for j, (i, var) in enumerate(problem.symbols.items()) if nodes[i][0] == "Int"}
    for (x, y), result in problem.products.items():
        budget.use()
        if result not in numbers or x == y:
            continue
        target = numbers[result]
        for a, b in ((x, y), (y, x)):
            other = numbers.get(b)
            if a not in indices or not other or numbers.get(a, 0)*other == target:
                continue
            # Preserve the rest of the assignment. In particular, a
            # nonzero fallback can be essential on the overflow path.
            q, r = divmod(target, other)
            for n in (q, q+1) if r else (q,):
                budget.use(len(nodes))
                candidate = values.copy()
                candidate[indices[a]] = n
                if kernel.matches(nodes, candidate):
                    yield candidate


def witnesses(nodes, problem, rows, budget):
    """Suggest concrete inputs for a source or instruction question."""
    # A single flipped bit often distinguishes a real contract from a
    # tautology. Checking it is cheaper than splitting the whole word.
    if len(problem.symbols) <= 32:
        for change in range(-1, len(problem.symbols)):
            budget.use(len(nodes))
            values = [(j == change) if nodes[i][0] == "Bool" else int(j == change)
                      for j, i in enumerate(problem.symbols)]
            if kernel.matches(nodes, values):
                yield values
    if problem.products:
        values = product_inputs(nodes, problem, rows, budget)
        if values is not None:
            yield values
    for numbers, atoms in assignments(problem, budget, with_atoms=True):
        # Auxiliaries for divisions and conditionals can be interleaved with
        # the original inputs. Only the latter belong in the certificate.
        values = [numbers.get(key, 0) if nodes[i][0] == "Int" else key in atoms
                  for i, key in problem.symbols.items()]
        budget.use(len(nodes))
        if kernel.matches(nodes, values):
            yield values
        elif problem.products:
            yield from adjust_factors(nodes, problem, values, numbers, budget)
    # A relaxed product can receive a value inconsistent with its factors.
    # Try small exact inputs before abandoning such a candidate.
    if problem.products and len(problem.symbols) <= 8:
        yield from small_inputs(nodes, problem, budget)


def small_inputs(nodes, problem, budget):
    """Suggest exact zero/one inputs for a small product question."""
    from itertools import product
    for choices in product((0, 1), repeat=len(problem.symbols)):
        budget.use(len(nodes))
        values = [n if nodes[i][0] == "Int" else bool(n)
                  for i, n in zip(problem.symbols, choices, strict=True)]
        if kernel.matches(nodes, values):
            yield values


def evidence(nodes, budget, *, problem=None):
    """Propose a witness or a refutation. Neither is a verification result."""
    nodes = kernel.well_formed(nodes)  # Once, since the search tries many candidates on it.
    if problem is None:
        problem = division_kernel.Problem(nodes, budget)
    initial = problem.propagate(set(), budget)
    if initial is None:
        return {"refutation": []}
    values = next(witnesses(nodes, problem, initial[1], budget), None)
    if values is not None:
        return {"witness": values}
    # Running out of candidate assignments is never evidence of impossibility.
    return {"refutation": refutation(problem, budget)}
