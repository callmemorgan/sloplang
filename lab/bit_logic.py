"""Exact bit operations expressed in integer and Boolean arithmetic.

For a signed word the top bit has negative weight. The other bits have
the same weights as in an unsigned word. A right shift is floor division
by a power of two, including for negative inputs.
"""

BINARY = {"&", "|", "^", "<<", ">>"}
SHIFTS = {"<<", ">>"}


def operation(node):
    return (node.kind == "complement" or
            node.kind == "binary" and node.args[1].text in BINARY)


def declared(check, node, env):
    """Find a width in a logical expression, even at a substituted call.

    Runtime nodes carry native types. Contracts use mathematical integers
    and retain the names of their own formals and fields.
    """
    k, args = node.kind, node.args
    scope = check.scope
    if k in ("variable", "NAME"):
        name = args[0].text if k == "variable" else node.text
        if name == "out":
            return getattr(scope, "result", None)
        for param, ty, mode in getattr(scope, "params", ()):
            if name == param:
                return ty if mode != "borrowed" else None
        if not hasattr(scope, "params"):
            return check.program.records[scope.node.args[0].text].get(name)
        if scope is check.fn:
            return check.word_locals.get(name)
    elif k == "proof_call":
        return check.program.functions[node.text].result
    elif k == "call":
        name = args[0].text
        if name == "old" and len(args) == 2:
            return declared(check, args[1], env)
        if name in check.program.bounds:
            return name
        if name == "widen":
            return "usize"
    elif k in ("index", "slot_index"):
        base = args[0]
        if base.kind == "NAME":
            return getattr(env.get(base.text), "element", None)
    elif k in ("field", "project", "length"):
        base, name = args
        if base.kind == "NAME" and base.text not in env and name.text in ("min", "max"):
            return next((ty for key, ty, _ in getattr(scope, "substitution", ()) if key == base.text),
                        base.text)
        ty = declared(check, base, env)
        if ty in check.program.records:
            return check.program.records[ty].get(name.text)
        if name.text == "len":
            return "usize"
    elif k in ("complement", "minus"):
        return declared(check, args[0], env)
    elif k in ("binary", "add", "sub"):
        left = declared(check, args[0], env)
        if left or (k == "binary" and args[1].text in SHIFTS):
            return left
        return declared(check, args[-1], env)
    elif k == "branch" and len(args) == 3:
        return declared(check, args[1], env) or declared(check, args[2], env)
    return None


def logical_width(check, node, env, expected):
    operands = node.args[:1]
    if node.kind == "binary" and node.args[1].text not in SHIFTS:
        operands += node.args[-1:]
    types = {declared(check, part, env) for part in operands} & check.program.bounds.keys()
    if len(types) > 1:
        check.reject(node, "contract_type", "bitwise operands need the same integer type")
    return next(iter(types), expected if expected in check.program.bounds else "usize")


def operand(check, value, ty, node, guard):
    """A logical operand must fit its selected word before bit extraction."""
    if guard is not None:
        lo, hi = check.program.bounds[ty]
        valid = check.ops.And(lo <= value, value <= hi)
        check.prove(check.ops.Implies(guard, valid), node, "contract_range",
                    f"integer expression may be outside {ty}", outcome={"value": value})
    return value


class Words:
    """Build word expressions. Remember the bits of intermediate results."""

    def __init__(self, ops):
        self.ops = ops
        self.known = {}
        self.tables = {}
        self.used = False

    def bits(self, x, width):
        key = id(x), width
        if key not in self.known:
            if self.ops.is_int_value(x):
                items = tuple(self.ops.BoolVal(bool(x.as_long() & (1<<k))) for k in range(width))
            else:
                items = tuple((x / (1<<k)) % 2 == 1 for k in range(width))
            self.known[key] = (x, items)
        return self.known[key][1]

    def remember(self, x, bits):
        # Keep x alive so a later expression cannot reuse its identity.
        self.known[id(x), len(bits)] = (x, bits)
        return x

    def constant(self, n, lo, hi):
        return self.ops.IntVal(lo + (n-lo) % (hi-lo+1))

    def shift(self, op, x, n, lo, hi):
        width = (hi-lo).bit_length()

        def by(k):
            # Invalid shifts have their own obligation. Their expression
            # must still be total on a branch that does not execute.
            if not 0 <= k < width:
                return self.ops.IntVal(0)
            if k == 0:
                return x
            if self.ops.is_int_value(x):
                value = x.as_long()
                return self.constant(value << k if op == "<<" else value >> k, lo, hi)
            if op == ">>":
                return x / (1<<k)
            return lo + (x*(1<<k)-lo) % (1<<width)

        if self.ops.is_int_value(n):
            return by(n.as_long())
        result = self.ops.IntVal(0)
        for k in reversed(range(width)):
            result = self.ops.If(n==k, by(k), result)
        if op == "<<" and self.ops.is_int_value(x) and x.as_long() == 1:
            self.remember(result, tuple(n==k for k in range(width)))
        return result

    def masked(self, x, mask, width, signed):
        """Extract one run of adjacent set bits at a time."""
        result = self.ops.IntVal(0)
        while mask:
            start = (mask & -mask).bit_length()-1
            run = mask >> start
            length = (run ^ (run+1)).bit_length()-1
            part = x if not start else x / (1<<start)
            if not (signed and start+length == width):
                part = part % (1<<length)
            result = result + part*(1<<start)
            mask -= ((1<<length)-1) << start
        return result

    def pointwise(self, op, x, y, lo, hi):
        """Try a small truth table before expanding the integer expression.

        These four operations treat each bit independently. Assign every
        source word either zero or all ones. At any one position the rows
        then cover every assignment of that bit, even with literal masks.
        A shift or ordinary arithmetic starts a new source word.
        """
        mask = hi-lo

        def table(value):
            if value is None:
                return (), (0,)
            if self.ops.is_int_value(value):
                return (), (value.as_long() & mask,)
            saved = self.tables.get((id(value), lo, hi))
            return saved[1:] if saved else ((value,), (0, mask))

        left, right = table(x), table(y)
        inputs = {id(v):v for v in (*left[0], *right[0])}
        if len(inputs) > 6:
            return self.expand(op, x, y, lo, hi)
        positions = {key:i for i,key in enumerate(inputs)}
        count = 1 << len(inputs)

        def extend(form):
            names, values = form
            places = [positions[id(v)] for v in names]
            return tuple(values[sum(((i >> p)&1)<<j for j,p in enumerate(places))] for i in range(count))

        a, b = extend(left), extend(right)
        if op == "~":
            rows = tuple(mask ^ v for v in a)
        elif op == "&":
            rows = tuple(u & v for u,v in zip(a,b,strict=True))
        elif op == "|":
            rows = tuple(u | v for u,v in zip(a,b,strict=True))
        elif op == "^":
            rows = tuple(u ^ v for u,v in zip(a,b,strict=True))
        else:
            raise ValueError("unknown pointwise bit operation")
        if len(set(rows)) == 1:
            return self.constant(rows[0], lo, hi)
        if rows == a:
            return x
        if rows == b:
            return y
        for j, value in enumerate(inputs.values()):
            if all(row == (mask if i & (1<<j) else 0) for i,row in enumerate(rows)):
                return value
        result = self.expand(op, x, y, lo, hi)
        self.tables[id(result), lo, hi] = result, tuple(inputs.values()), rows
        return result

    def combine(self, op, x, y, lo, hi):
        self.used = True
        if op in SHIFTS:
            return self.shift(op, x, y, lo, hi)
        return self.pointwise(op, x, y, lo, hi)

    def expand(self, op, x, y, lo, hi):
        width = (hi-lo).bit_length()
        ops = self.ops
        if op == "~":
            return self.remember((lo+hi)-x, tuple(ops.Not(bit) for bit in self.bits(x,width)))
        if ops.is_int_value(x):
            x, y = y, x
        if ops.is_int_value(y):
            n = y.as_long()
            mask = n % (1<<width)
            if mask.bit_count() > width//2:
                both = x-self.masked(x, (1<<width)-1-mask, width, lo<0)
            else:
                both = self.masked(x, mask, width, lo<0)
            if op == "&":
                return both
            # x+y is xor plus twice the common bits, also with sign extension.
            return x+y-both*(1 if op == "|" else 2)
        result = ops.IntVal(0)
        bits = []
        for i, (a,b) in enumerate(zip(self.bits(x,width), self.bits(y,width), strict=True)):
            bit = ops.And(a,b) if op == "&" else ops.Or(a,b) if op == "|" else a!=b
            weight = -(1<<i) if lo<0 and i==width-1 else 1<<i
            result = result + ops.If(bit, weight, 0)
            bits.append(bit)
        return self.remember(result, tuple(bits))


def small_witness(ops, solver, assumptions):
    """Try concrete words against all facts after an inconclusive search.

    A small model can demonstrate that a contract constrains its output
    or that an operation fails. It can never rule out a counterexample.
    """
    goal = ops.And(*solver.assertions(), *assumptions)
    seen = set()
    pending = [goal]
    symbols = []
    while pending:
        term = pending.pop()
        if term.get_id() in seen:
            continue
        seen.add(term.get_id())
        if len(seen) > 4096 or len(symbols) > 32 or not ops.is_app(term):
            return None
        if term.decl().kind() == ops.Z3_OP_UNINTERPRETED:
            if term.num_args() or not (ops.is_int(term) or ops.is_bool(term)):
                return None
            symbols.append(term)
        pending.extend(term.children())

    for default, alternate in ((0,1), (1,0), (1,2), (0,-1)):
        for flip in range(-1,len(symbols)):
            model = ops.Model(ctx=goal.ctx)
            for j, term in enumerate(symbols):
                value = alternate if j == flip else default
                model.update_value(term, ops.IntVal(value, goal.ctx) if ops.is_int(term)
                                   else ops.BoolVal(bool(value), goal.ctx))
            if ops.is_true(model.eval(goal, model_completion=True)):
                return model
    return None
