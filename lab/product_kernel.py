"""Derive integer bounds for products using the signs of known inequalities."""

from . import integer_kernel as kernel


class Problem(kernel.Problem):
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

    def expand(self, left, right, *, create=False):
        """Distribute two linear forms, sharing x*y with y*x."""
        self.budget.use(1+len(left)*len(right))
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
