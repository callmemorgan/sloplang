"""Explain a failed local proof using the assignment the kernel already checked.

Nothing here can discharge an obligation. Replay of a saved file never needs
this diagnostic evaluator or its optional search for a quantified subterm.
"""

from bisect import bisect_right
from collections.abc import Callable
from dataclasses import dataclass

from . import integer_kernel as kernel, range_kernel, replay_terms as rt, slice_terms


@dataclass(frozen=True)
class Cells:
    """A default and sorted changes of value, including at negative indices."""

    default: int = 0
    changes: tuple = ()

    def at(self, i):
        pos = bisect_right(self.changes, i, key=lambda pair: pair[0])
        return self.changes[pos-1][1] if pos else self.default

    def store(self, i, value):
        changes = dict(self.changes)
        changes[i+1] = self.at(i+1)
        changes[i] = value
        return Cells(self.default, tuple(sorted(changes.items())))

    def describe(self, start, size):
        # Report an ordinary sparse slice, without iterating over its
        # declared length. Choose a frequent value to keep the list short.
        if size < 0:
            raise ValueError("invalid slice length")
        if not size:
            return {"len": 0, "default": 0, "items": []}
        end = start+size
        cuts = [(start, self.at(start))]
        cuts.extend((i, v) for i, v in self.changes if start < i < end)
        cuts.append((end, 0))
        counts = {}
        for (i, v), (j, _) in zip(cuts, cuts[1:]):
            counts[v] = counts.get(v, 0)+j-i
        default = max(counts, key=counts.get)
        if size-counts[default] > range_kernel.MAX_CELLS:
            return {"len": size, "symbolic": True}
        items = [[k-start, v] for (i, v), (j, _) in zip(cuts, cuts[1:])
                 if v != default for k in range(i, j)]
        return {"len": size, "default": default, "items": items}


def assignment(facts, witness):
    """Recover free names and array identities before scalar read lowering."""
    nodes = rt.encode(facts)
    if type(witness) is dict:
        values = range_kernel.fixed_values(nodes, witness["values"])
        for key, value in values.items():
            if key[0] == "Array":
                values[key] = Cells(value[0], tuple(map(tuple, value[1])))
    else:
        # All reads have been checked, including reads used as indices.
        terms = kernel.values_of(slice_terms.lower(nodes), witness)
        values = {}
        for i, node in enumerate(nodes):
            if node[0] in ("Int", "Bool"):
                values[node] = terms[i]
            elif node[0] == "read" and terms[node[2]] is not None:
                key = "Array", node[1]
                values[key] = values.get(key, Cells()).store(terms[node[2]], terms[i])
    return Model(values, kernel.Budget(), complete=True)


@dataclass(frozen=True)
class Computed:
    """Read a computed array on demand, without allocating the whole output."""

    at: Callable[[int], int]

    def store(self, index, value):
        return Computed(lambda i: value if i == index else self.at(i))

    def describe(self, start, size):
        if size < 0:
            raise ValueError("invalid slice length")
        if size > range_kernel.MAX_CELLS:
            return {"len": size, "symbolic": True}
        items = [[i, value] for i in range(size) if (value := self.at(start+i))]
        return {"len": size, "default": 0, "items": items}


class Unbound(ValueError):
    """A helper result is unavailable on this path."""


class Model:
    """Concrete inputs for display or one isolated replay of a helper body."""

    ops = rt

    def __init__(self, values, budget, *, complete=False):
        self.values = values
        self.budget = budget
        self.complete = complete

    def frame(self):
        # Body replay must use exactly the inputs and earlier results
        # bound in this call, even when a display requests completion.
        return Model({}, self.budget)

    def update_value(self, variable, value):
        if variable.op == "array" and isinstance(value, (Cells, Computed)):
            key = "Array", variable.args[0]
        elif variable.op in ("Int", "Bool") and value.op == variable.op.lower():
            key = variable.op, variable.args[0]
            value = value.args[0]
        else:
            raise ValueError("expected a concrete binding")
        self.values[key] = value

    def lookup(self, key):
        if key not in self.values:
            # An unused parameter may be absent from the question. In a
            # helper body an unbound result must remain unknown.
            if not self.complete:
                raise Unbound("missing a helper binding")
            self.values[key] = {"Array": Cells(), "Int": 0, "Bool": False}[key[0]]
        return self.values[key]

    def quantified(self, term):
        from . import local_ranges

        # An output or guard may itself be a predicate over a slice.
        # Check either answer on the complete input, never on samples.
        nodes = rt.encode_value(term)
        inputs = []
        for key in range_kernel.inputs(nodes):
            value = self.lookup(key)
            if isinstance(value, Computed):
                raise Unbound("computed array has no fixed breakpoints")
            if isinstance(value, Cells):
                value = [value.default, list(map(list, value.changes))]
            inputs.append(value)
        for truth in (True, False):
            question = nodes if truth else [*nodes, ("not", len(nodes)-1)]
            try:
                proof, _ = local_ranges.search(question, self.budget, values=inputs)
            except kernel.Unsupported:
                continue
            if proof is None or proof.get("values") != inputs:
                raise ValueError("wrong inputs for a diagnostic predicate")
            range_kernel.check(question, proof, self.budget, witness=True)
            return truth
        raise ValueError("could not evaluate a quantified result")

    def eval(self, term, *, model_completion=False):
        seen = {}

        def visit(t):
            key = id(t)
            if key not in seen:
                self.budget.use(1+len(t.args))
                seen[key] = evaluate(t)
            return seen[key]

        def evaluate(t):
            op, args = t.op, t.args
            if op in ("bool", "int"):
                return args[0]
            if op in ("Int", "Bool"):
                return self.lookup((op, args[0]))
            if op == "array":
                return self.lookup(("Array", args[0]))
            if op == "read":
                return self.lookup(("Array", args[0])).at(visit(args[1]))
            if op == "lambda":
                # Capture a snapshot. A later statement or nested array
                # definition can bind another variable with the same name.
                name, body = args
                bindings = self.values.copy()

                def at(i):
                    self.budget.use(1+len(bindings))
                    frame = Model({**bindings, ("Int", name):i}, self.budget, complete=self.complete)
                    return frame.eval(body).as_long()

                return Computed(at)
            if op == "prefix":
                data, byte, end = map(visit, args)
                lo, hi = sorted((0, end))
                if isinstance(data, Cells):
                    cuts = [lo, *(i for i, _ in data.changes if lo < i < hi), hi]
                    count = sum(b-a for a, b in zip(cuts, cuts[1:]) if data.at(a) == byte)
                else:
                    self.budget.use(hi-lo)
                    count = sum(data.at(i) == byte for i in range(lo, hi))
                return -count if end < 0 else count
            if op == "fill":
                return Cells(visit(args[0]))
            if op == "store":
                return visit(args[0]).store(visit(args[1]), visit(args[2]))
            if op == "select":
                return visit(args[0]).at(visit(args[1]))
            if op in ("if", "array_if"):
                return visit(args[1] if visit(args[0]) else args[2])
            if op in ("and", "or", "=>"):
                # A skipped helper may leave its result unbound. Either
                # false conjunct (or true disjunct) still settles a guard.
                decisive = op != "and"
                missing = False
                for j, arg in enumerate(args):
                    try:
                        value = visit(arg)
                    except Unbound:
                        missing = True
                        continue
                    if op == "=>" and j == 0:
                        value = not value
                    if value is decisive:
                        return decisive
                if missing:
                    raise Unbound("unknown guard")
                return not decisive
            if op == "forall":
                return self.quantified(t)
            operands = [("bool" if type(v) is bool else "int", v) for v in map(visit, args)]
            return kernel.value_of([*operands, (op, *range(len(args)))], [])

        result = visit(term)
        return result if isinstance(result, (Cells, Computed)) else rt.term(result)

    def describe_array(self, data, start, size):
        return self.eval(data).describe(start, size)
