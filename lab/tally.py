"""Finite proof rules for counting occurrences of a byte in a slice."""


class Counts:
    """P(data, byte, end) counts the prefix ending just before end.

    A subrange contributes the difference of two prefixes. For validity
    checking we need only instances of the adjacent-cell recurrence and
    monotonicity at the observed endpoints. Every real count satisfies
    those facts. An abstract counterexample need not be a concrete input.
    """

    def __init__(self):
        self.positions = {}
        self.counter = None

    def __call__(self, check, view, byte):
        import z3

        if view.literal is not None and len(view.literal) <= 128:
            return sum((z3.If(byte == b, 1, 0) for b in view.literal), z3.IntVal(0))
        if self.counter is None:
            self.counter = z3.Function("byte_prefix", view.data.sort(), z3.IntSort(), z3.IntSort(), z3.IntSort())
        data = view.data
        seen = self.positions.setdefault((data, byte), {})

        def prefix(pos):
            pos = z3.simplify(pos)
            if pos in seen:
                return seen[pos]
            count = self.counter(data, byte, pos)
            # Extend the differences to negative mathematical indices
            # as well. Actual slice accesses are checked separately.
            check.add(z3.Implies(pos == 0, count == 0))
            for at, prior in seen.items():
                delta = pos-at
                change = count-prior
                check.add(z3.Implies(delta >= 0, z3.And(0 <= change, change <= delta)),
                          z3.Implies(delta < 0, z3.And(delta <= change, change <= 0)),
                          z3.Implies(delta == 1, change == z3.If(data[at] == byte, 1, 0)),
                          z3.Implies(delta == -1, -change == z3.If(data[pos] == byte, 1, 0)))
            seen[pos] = count
            return count

        return prefix(view.start+view.length)-prefix(view.start)
