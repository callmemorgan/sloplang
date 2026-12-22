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
        self.used = False

    def __call__(self, check, view, byte):
        ops = check.ops
        if view.literal is not None and len(view.literal) <= 128:
            return sum((ops.If(byte == b, 1, 0) for b in view.literal), ops.IntVal(0))
        if view.parts:
            if __package__:
                from .byte_logic import pieces
            else:
                from byte_logic import pieces
            parts = pieces(view)
            if len(parts) > 1:
                return sum((self(check, part, byte) for part in parts), ops.IntVal(0))
        data = view.data
        end = view.start + view.length
        self.used = True
        if check.program.replaying:
            return ops.prefix(data, byte, end) - ops.prefix(data, byte, view.start)

        if self.counter is None:
            self.counter = ops.Function("byte_prefix", data.sort(), ops.IntSort(), ops.IntSort(), ops.IntSort())
        seen = self.positions.setdefault((data, byte), {})

        def prefix(pos):
            raw = self.counter(data, byte, pos)
            pos = ops.simplify(pos)
            if pos not in seen:
                count = self.counter(data, byte, pos)
                # Give Z3 valid consequences of the prefix definition.
                # Keep these hints out of the certificate. Its checker
                # reconstructs its own rules from the original counts.
                facts = [ops.Implies(pos == 0, count == 0)]
                for at, prior in seen.items():
                    delta = pos-at
                    change = count-prior
                    facts.extend((
                        ops.Implies(delta >= 0, ops.And(0 <= change, change <= delta)),
                        ops.Implies(delta < 0, ops.And(delta <= change, change <= 0)),
                        ops.Implies(delta == 1, change == ops.If(data[at] == byte, 1, 0)),
                        ops.Implies(delta == -1, -change == ops.If(data[pos] == byte, 1, 0))))
                check.solver.add(*check.terms(facts))
                seen[pos] = count
            return raw

        return prefix(end)-prefix(view.start)


def possible(facts, model):
    """Require actual byte counts for an affirmative solver answer."""
    from . import integer_kernel as kernel, integer_terms, range_kernel, range_search

    nodes, variables = integer_terms.encode(facts, ranges=True)
    if not any(n[0] == "prefix" for n in nodes):
        return True
    proposal = range_search.count_evidence(nodes, variables, model, kernel.Budget())
    witness = "witness" in proposal
    proof = proposal["witness" if witness else "refutation"]
    range_kernel.check(nodes, proof, kernel.Budget(), witness=witness)
    return witness
