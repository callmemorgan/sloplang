"""Derive bounds for integer division only on paths with a valid divisor."""

from . import integer_kernel as kernel, product_kernel


def neg(form):
    return kernel.linear({}, form, 1, -1)


class Problem(product_kernel.Problem):
    """Use quotient/remainder equations, signs and strict remainder bounds.

    The Slop verifier and the instruction decoders prove definedness as
    separate obligations. No arithmetic rule below assumes a branch is
    reachable or takes a division by zero as a fact.

    Equal operands share one quotient even where the divisor can be zero.
    So an undefined division must have some fixed value for each pair of
    operands. The rules would be wrong if it could differ between uses.
    """

    def __init__(self, nodes, budget):
        self.divisions = {}
        super().__init__(nodes, budget)

    def operation(self, op, args):
        if op not in ("div", "mod", "quot"):
            return super().operation(op, args)
        a, d = args
        signed = op == "quot"
        if d.keys() <= {0}:
            n = d.get(0, 0)
            if not signed and n > 0:
                return super().operation(op, args)
            if signed and n and a.keys() <= {0}:
                value = kernel.trunc_div(a.get(0, 0), n)
                return {0: value} if value else {}
            if n == 0 or (n < 0 and not signed):
                return self.integer()
        key = signed, tuple(sorted(a.items())), tuple(sorted(d.items()))
        if key not in self.divisions:
            q = self.integer()
            difference = kernel.linear(a, self.expand(q, d, create=True), 1, -1)
            if signed:
                self.truncate(a, d, q, difference)
                self.divisions[key] = q, difference
            else:
                r = self.integer()
                self.floor(a, d, q, r, difference)
                self.divisions[key] = q, r
            # Some compilers select a narrower unsigned instruction on
            # the nonnegative branch of an otherwise signed division.
            other = self.divisions.get((not signed, *key[1:]))
            if other is not None:
                guards = self.le({}, a), -self.le(d, {})
                for x, y in zip(self.divisions[key], other, strict=True):
                    self.imply(guards, self.le(x, y), self.le(y, x))
        return self.divisions[key][op == "mod"]

    def strengthen(self, rows):
        super().strengthen(rows)
        # A common overflow guard compares x to floor(limit / d).
        # For d > 0 this is equivalent to comparing x*d to limit.
        # Only connect products that already occur in the question.
        for (signed, dividend, divisor), (q, r) in self.divisions.items():
            if signed or len(divisor) != 1:
                continue
            (index, coefficient), = divisor
            if not index or coefficient != 1:
                continue
            a, d = dict(dividend), dict(divisor)
            valid = -self.le(d, {})
            limits = [(q, a)]
            if a.get(index) == -1:
                # For d > 0, adding one divisor increases the quotient
                # by one and leaves the remainder unchanged.
                top = kernel.linear(a, d)
                limit = kernel.linear(q, {0: 1})
                limits.append((limit, top))
                other = self.divisions.get((False, tuple(sorted(top.items())), divisor))
                if other is not None:
                    for left, right in zip((limit, r), other, strict=True):
                        self.imply((valid,), self.le(left, right), self.le(right, left))
            for (i, j), result in self.products.items():
                self.budget.use()
                if index not in (i, j):
                    continue
                x = {j if i == index else i: 1}
                if x == q:
                    continue
                for bound, total in limits:
                    small = self.le(x, bound)
                    fits = self.le({result: 1}, total)
                    self.imply((valid, small), fits)
                    self.imply((valid, fits), small)

    def imply(self, guards, *claims):
        if -1 in guards:
            return
        for claim in claims:
            if claim != 1:
                self.clause(*(-g for g in guards if g != 1), claim)

    def floor(self, a, d, q, r, difference):
        """The logical operators and unsigned division require d > 0."""
        pos = -self.le(d, {})
        nonnegative = self.le({}, a)
        self.imply((pos,), self.le(difference, r), self.le(r, difference),
                   self.le({}, r), -self.le(d, r))
        self.imply((pos, nonnegative), self.le({}, q), self.le(q, a), self.le(r, a))
        self.imply((pos, -nonnegative), self.le(a, q), -self.le({}, q))
        self.imply((pos, self.le(d, {0: 1})), self.le(q, a), self.le(a, q), self.le(r, {}))
        self.imply((pos, nonnegative, -self.le(d, a)), self.le(q, {}), self.le(a, r))
        # A positive loop measure strictly decreases when divided by
        # at least two, even if positivity holds only inside the loop.
        self.imply((nonnegative, -self.le(d, {0: 1})), self.le(kernel.linear(q, {}, 2), a))

    def truncate(self, a, d, q, r):
        """Within each sign case, the magnitudes obey ordinary division."""
        for negative, x in ((False, a), (True, neg(a))):
            sign = -self.le({}, a) if negative else self.le({}, a)
            remainder = neg(r) if negative else r
            for minus, y in ((False, d), (True, neg(d))):
                valid = -self.le(y, {})
                guards = sign, valid
                quotient = q if negative == minus else neg(q)
                self.imply(guards, self.le({}, quotient), self.le(quotient, x),
                           self.le({}, remainder), self.le(remainder, x), -self.le(y, remainder))
                unit = self.le(y, {0: 1})
                self.imply((*guards, unit), self.le(x, quotient), self.le(remainder, {}))
                # Only a unit divisor can preserve a nonzero magnitude.
                self.imply((*guards, -unit, -self.le(x, {})), -self.le(x, quotient))
                self.imply((*guards, -self.le(y, x)), self.le(quotient, {}), self.le(x, remainder))


class InstructionProblem(Problem):
    """Extra arithmetic facts for linked code.

    The instruction checker constructs and replays its proof in memory.
    Keep these extra clauses out of saved source proof row numbers.
    """

    def strengthen(self, rows):
        super().strengthen(rows)
        for (i, j), result in self.products.items():
            self.budget.use(4)
            y = {j: 1}
            # Word decoders can conceal a factor's sign until the branch
            # is chosen. Both sign cases apply at zero, forcing xy == 0.
            for sign in (-1, 1):
                a = self.le({}, {i: sign})
                self.imply((a, self.le({}, y)), self.le({}, {result: sign}))
                self.imply((a, self.le(y, {})), self.le({result: sign}, {}))
        for (signed, dividend, divisor), (q, _) in self.divisions.items():
            if len(divisor) != 1:
                continue
            (index, coefficient), = divisor
            if not index or abs(coefficient) != 1:
                continue
            if signed and coefficient == 1:
                self.signed_limits(dict(dividend), dict(divisor), q, index)
            elif not signed:
                self.magnitude_limits(dict(dividend), dict(divisor), q, index, coefficient)

    def magnitude_limits(self, a, d, q, index, factor):
        # Unsigned instructions can divide magnitudes after the compiler
        # negates one or both signed factors. Apply the floor rule to the
        # actual signed forms, under the positive-divisor guard.
        positive = -self.le(d, {})
        # When the numerator is at least the positive divisor, the
        # quotient is nonzero. Its negation is strictly negative.
        self.imply((positive, self.le(d, a)), -self.le(q, {}))
        for (i, j), result in self.products.items():
            self.budget.use()
            if index not in (i, j):
                continue
            x = j if i == index else i
            if q == {x: 1}:
                continue
            for sign in (-1, 1):
                if sign == factor == 1:
                    continue  # Already added by the source rules.
                limit = self.le({x: sign}, q)
                fits = self.le({result: sign*factor}, a)
                self.imply((positive, limit), fits)
                self.imply((positive, fits), limit)

    def signed_limits(self, a, d, q, index):
        """Turn a truncating quotient comparison into a product comparison.

        Truncation toward zero is floor for a nonnegative ratio, ceiling
        otherwise. Multiplication by a negative divisor reverses order.
        Each equivalence requires a nonzero divisor of the stated sign.
        """
        for (i, j), result in self.products.items():
            self.budget.use()
            if index not in (i, j):
                continue
            x = {j if i == index else i: 1}
            if x == q:
                continue
            product = {result: 1}
            nonnegative = self.le({}, a)
            for positive, divisor in ((True, d), (False, neg(d))):
                valid = -self.le(divisor, {})
                for plus, sign in ((True, nonnegative), (False, -nonnegative)):
                    limit = self.le(x, q) if plus == positive else self.le(q, x)
                    fits = self.le(product, a) if plus else self.le(a, product)
                    self.imply((valid, sign, limit), fits)
                    self.imply((valid, sign, fits), limit)
