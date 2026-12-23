"""Derive integer bounds for products using the signs of known inequalities."""

from . import integer_kernel as kernel


def order(row):
    """Read a unit inequality as lo + gap <= hi, with 0 for a missing side."""
    lo = hi = 0
    for i, coefficient in row.items():
        if not i:
            continue
        if coefficient == 1 and not lo:
            lo = i
        elif coefficient == -1 and not hi:
            hi = i
        else:
            return None
    if lo or hi:
        return lo, row.get(0, 0), hi
    return None


class ModelProblem(kernel.Problem):
    """Relax each distinct x*y to an integer and preserve distributivity.

    Any solution of the original question extends to this one by assigning
    each fresh variable its actual product. A refutation therefore suffices.
    Witnesses must always be evaluated on the original question.
    """

    def __init__(self, nodes, budget):
        self.products = {}
        self.budget = budget
        super().__init__(nodes)
        if self.products:
            state = self.propagate(set(), budget)
            if state is not None:
                self.strengthen(state[1])

    def operation(self, op, args):
        if op == "*" and all(form.keys() - {0} for form in args):
            return self.expand(*args, create=True)
        return super().operation(op, args)

    def expand(self, left, right, *, create=False, budget=None):
        """Distribute two linear forms, sharing x*y with y*x."""
        (budget or self.budget).use(1+len(left)*len(right))
        form = {}
        for x, a in left.items():
            for y, b in right.items():
                if x and y:
                    key = min(x, y), max(x, y)
                    if key not in self.products:
                        if not create:
                            return None
                        if len(self.products) >= kernel.MAX_NODES:
                            raise kernel.Unsupported("too many distinct products")
                        self.products[key] = next(iter(self.integer()))
                    k = self.products[key]
                else:
                    # Variable zero stands for the integer one.
                    k = x or y
                form[k] = kernel.number(form.get(k, 0) + a*b)
        return {k: c for k, c in form.items() if c}

    def strengthen(self, rows):
        # Unit propagation made both inequalities mandatory. If A <= 0
        # and B <= 0 then A*B >= 0. Only use pairs whose monomials we
        # already have. In particular, this cannot create a new product.
        for i, left in enumerate(rows):
            for right in rows[i:]:
                product = self.expand(left, right)
                if product:
                    self.clause(self.le({}, product))


class Problem(ModelProblem):
    """Derive extra bounds for source and instruction questions.

    Keep the original rule order for runtime model rows. Their existing
    certificates refer to inequality and clause numbers.
    """

    def __init__(self, nodes, budget):
        self.choices = {}
        super().__init__(nodes, budget)

    def operation(self, op, args):
        before = self.variables
        result = super().operation(op, args)
        if op == "if" and self.variables > before:
            self.choices[self.variables] = args
        return result

    def choice_bounds(self, rows):
        """Combine bounds on the two arms of a conditional integer.

        In particular, decoding an unsigned word by subtracting the
        modulus only on the high half gives a signed, bounded factor.
        """
        bounds = {}

        def key(form, sign=1):
            self.budget.use(1+len(form))
            return tuple(sorted((x, sign*c) for x, c in form.items() if x))

        def remember(row):
            form = key(row)
            upper = -row.get(0, 0)
            bounds[form] = min(bounds.get(form, upper), upper)

        def upper(term, sign, guard):
            target = key(term, sign)
            bound = bounds.get(target) if target else 0
            if abs(guard) in self.bounds:
                premise = self.bounds[abs(guard)]
                if guard < 0:
                    premise = kernel.opposite(premise)
                if key(premise) == target:
                    n = -premise.get(0, 0)
                    bound = n if bound is None else min(n, bound)
            if bound is not None:
                return kernel.number(bound + sign*term.get(0, 0))

        for row in rows:
            remember(row)
        for result, (test, yes, no) in self.choices.items():
            for sign in (1, -1):
                a, b = upper(yes, sign, test), upper(no, sign, -test)
                if a is not None and b is not None:
                    limit = max(a, b)
                    row = {result: sign, 0: -limit} if limit else {result: sign}
                    remember(row)
                    self.clause(self.le(row, {}))
                    yield row

    def strengthen(self, rows):
        if self.choices:
            rows = rows + list(self.choice_bounds(rows))
        for (x, y), square in self.products.items():
            if x == y:
                # x² >= |x| for every integer, including 0, 1 and -1.
                for sign in (-1, 0, 1):
                    self.clause(self.le({x: sign} if sign else {}, {square: 1}))
        self.equal_products(rows)
        super().strengthen(rows + self.tighten(rows))

    def ordered_products(self, rows, budget):
        """Scale a chain of inequalities by a common factor of known sign."""
        if len(self.products) < 2:
            return []
        # An edge x -> y of weight d means x+d <= y. Vertex 0 denotes
        # zero, not the constant coefficient of an inequality.
        edges = {}
        for row in rows:
            budget.use(1+len(row))
            if relation := order(row):
                lo, gap, hi = relation
                node = edges.setdefault(lo, {})
                node[hi] = max(gap, node.get(hi, gap))

        def bounds(start):
            # Along a path the gaps add, even when one is negative.
            # A simple path visits each source at most once. Bound the
            # passes in case contradictory rows form a positive cycle.
            known, todo = {start: 0}, {start: 0}
            for _ in range(len(edges)):
                if not todo:
                    break
                changed = {}
                for x, offset in todo.items():
                    for y, gap in edges.get(x, {}).items():
                        budget.use()
                        d = kernel.number(offset+gap)
                        if y not in known or d > known[y]:
                            known[y] = d
                            changed[y] = d
                todo = changed
            return known

        groups = {}
        for (x, y), product in self.products.items():
            budget.use(2)
            groups.setdefault(x, {})[y] = product
            groups.setdefault(y, {})[x] = product

        lower, extra = bounds(0), []
        for factor, products in groups.items():
            if len(products) < 2:
                continue
            if lower.get(factor, -1) >= 0:
                sign = 1
            elif bounds(factor).get(0, -1) >= 0:
                sign = -1
            else:
                continue
            for x, left in products.items():
                for y, gap in sorted(bounds(x).items()):
                    budget.use()
                    if gap < 0 or y == x or y not in products:
                        continue
                    lo, hi = (left, products[y]) if sign == 1 else (products[y], left)
                    if gap == 0 and edges.get(lo, {}).get(hi, -1) >= 0:
                        continue
                    if len(rows)+len(extra) >= kernel.MAX_ROWS:
                        raise kernel.Unsupported("too many product bounds")
                    # (x+d)*w <= y*w if w>=0. Reverse both sides if w<=0.
                    row = {lo: 1, hi: -1}
                    if gap:
                        row[factor] = sign*gap
                    extra.append(row)
        return extra

    def refute_rows(self, rows, steps, budget, depth):
        # Existing certificates index the original rows. Only extend
        # them on request, and never accept supplied bounds as evidence.
        if type(steps) is list and steps and steps[0] == "ordered":
            if len(steps) != 2 or depth > kernel.MAX_DEPTH:
                raise kernel.Invalid("invalid product ordering proof")
            extra = self.ordered_products(rows, budget)
            if not extra:
                raise kernel.Invalid("no ordered products in this case")
            rows, steps = rows+extra, steps[1]
        super().refute_rows(rows, steps, budget, depth)

    def propagate(self, fixed, budget):
        """Use newly fixed signs and factor bounds within a single proof branch."""
        state = super().propagate(fixed, budget)
        if not fixed or not self.products or state is None:
            return state
        active, rows, pending = state
        limits = {}
        for row in rows:
            budget.use(1+len(row))
            if len(row) - (0 in row) == 1:
                x = next(i for i in row if i)
                sign = row[x]
                key = x, sign
                if key not in limits or row.get(0, 0) > limits[key].get(0, 0):
                    limits[key] = row

        def selected(x):
            # A match may carry a payload through several nested arms.
            # Follow aliases only to earlier variables of the same DAG.
            while x in self.choices:
                budget.use()
                guard, a, b = self.choices[x]
                if guard not in active and -guard not in active:
                    break
                arm = a if guard in active else b
                if len(arm) != 1:
                    return arm
                y, coefficient = next(iter(arm.items()))
                if coefficient != 1 or not 0 < y < x:
                    return arm
                x = y
            return {x: 1}

        for (x, y), z in self.products.items():
            # If an operand is chosen by a conditional, distribute its
            # selected arm. No guessed operand can enter the proof.
            if x in self.choices or y in self.choices:
                result = self.expand(selected(x), selected(y), budget=budget)
                if result is not None:
                    diff = kernel.linear(result, {z: 1}, 1, -1)
                    if diff:
                        rows.extend((diff, kernel.linear({}, diff, 1, -1)))
        rows.extend(self.corners(limits, budget))
        return active, rows, pending

    def corners(self, limits, budget):
        # A bilinear product on a rectangle takes its extrema at
        # corners. Products occur in construction order, so a bound
        # on x*y can serve as a factor bound for (x*y)*z.
        def endpoints(x):
            return limits[x, -1].get(0, 0), -limits[x, 1].get(0, 0)

        for (x, y), result in self.products.items():
            budget.use(8)
            if all((i, sign) in limits for i in (x, y) for sign in (-1, 1)):
                values = [kernel.number(a*b) for a in endpoints(x) for b in endpoints(y)]
                lo, hi = min(values), max(values)
                if x == y:
                    lo = max(0, lo)
                for sign, c in ((-1, lo), (1, -hi)):
                    prior = limits.get((result, sign))
                    if prior is None or prior.get(0, 0) < c:
                        row = {result: sign, 0: c} if c else {result: sign}
                        limits[result, sign] = row
                        yield row

    def tighten(self, rows):
        """Project a known interval through a short chain of inequalities."""
        limits = {}
        pairs = []
        for row in rows:
            keys = row.keys() - {0}
            self.budget.use(1+len(keys))
            if len(keys) == 1:
                x, = keys
                key = x, row[x]
                if key not in limits or row.get(0, 0) > limits[key].get(0, 0):
                    limits[key] = row
            elif len(keys) == 2:
                pairs.append((row, sorted(keys)))
        original = limits.copy()
        # For example k<n and n<=65535 give k<=65534. Every added
        # bound is an ordinary positive elimination of mandatory rows.
        for _ in range(4):
            changed = False
            for row, (x, y) in pairs:
                for keep, drop in ((x, y), (y, x)):
                    self.budget.use(4)
                    other = limits.get((drop, -1 if row[drop] > 0 else 1))
                    if other is None:
                        continue
                    result = kernel.eliminate(row, other, drop)
                    key = keep, result[keep]
                    if key not in limits or result.get(0, 0) > limits[key].get(0, 0):
                        limits[key] = result
                        changed = True
            if not changed:
                break
        for row in self.corners(limits, self.budget):
            self.clause(self.le(row, {}))
        # Retain only tightened bounds on the factors themselves.
        factors = {x for pair in self.products for x in pair}
        return [r for key, r in limits.items() if key[0] in factors and original.get(key) != r]

    def equal_products(self, rows):
        """Pair identical factors even when a guard gives them different names."""
        roots = {}

        def root(x):
            while x in roots:
                self.budget.use()
                x = roots[x]
            return x

        edges = set()
        for row in rows:
            if 0 not in row and len(row) == 2 and set(row.values()) == {-1, 1}:
                x, y = sorted(row, key=row.get)
                if (y, x) in edges:
                    a, b = root(x), root(y)
                    if a != b:
                        roots[max(a, b)] = min(a, b)
                edges.add((x, y))
        same = {}
        for (x, y), var in self.products.items():
            key = tuple(sorted((root(x), root(y))))
            other = same.setdefault(key, var)
            if other != var:
                self.clause(self.le({var: 1}, {other: 1}))
                self.clause(self.le({other: 1}, {var: 1}))
