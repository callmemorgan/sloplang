"""Finite proof rules for byte counts and exact evaluation of fixed inputs."""

from . import integer_kernel as kernel


def actual(g, source, byte, end, scope):
    """Integrate the step function supplied for a complete array witness.

    Prefixes at negative indices count backwards from zero. Differences
    therefore describe all subranges, even on unreachable branches.
    """
    op, *args = g.source[source]
    put = g.put
    zero = put("int", 0)

    def matches(value, amount):
        return put("if", put("=", value, byte), amount, zero)

    if op == "array":
        default, changes = g.fixed["Array", args[0]]
        last = put("int", default)
        total = matches(last, end)
        # A breakpoint b changes the value at all i >= b. Its signed
        # contribution on [0,end) is max(end-b,0) - max(-b,0).
        for b, v in changes:
            start = put("int", b)
            length = put("if", put(">", end, start), put("-", end, start), zero)
            length = put("-", length, put("int", max(-b, 0)))
            value = put("int", v)
            total = put("+", put("-", total, matches(last, length)), matches(value, length))
            last = value
        return total
    if op == "fill":
        return matches(g.visit(args[0], scope), end)
    if op == "store":
        before, at, value = args
        index = g.visit(at, scope)
        # A single replacement only changes the count at its own index.
        one = put("int", 1)
        length = put("-", put("if", put(">", end, index), one, zero),
                     put("if", put(">", zero, index), one, zero))
        prior = prefix(g, before, byte, end, scope)
        removed = matches(g.select(before, index, scope), length)
        return put("+", put("-", prior, removed), matches(g.visit(value, scope), length))
    if op == "array_if":
        test, yes, no = args
        return put("if", g.visit(test, scope), prefix(g, yes, byte, end, scope),
                   prefix(g, no, byte, end, scope))
    if op == "lambda":
        # A computed array can change at every position. Read every
        # element only for a short, fully determined endpoint.
        n = endpoint(g, end)
        if abs(n) > 128:
            raise kernel.Unsupported("computed byte count exceeds the witness limit")
        total = zero
        for i in range(min(0, n), max(0, n)):
            item = g.select(source, put("int", i), scope)
            total = put("+", total, matches(item, put("int", 1)))
        return put("neg", total) if n < 0 else total
    raise kernel.Unsupported("expected a byte array for a count witness")


def endpoint(g, index):
    """Evaluate an endpoint only when it contains no unfixed symbols."""
    key = "endpoint", index
    if key not in g.memo:
        op, *args = g.nodes[index]
        g.budget.use(1+len(args))
        if op in ("Bool", "Int", "read"):
            raise kernel.Unsupported("computed byte count needs a fixed endpoint")
        if op in ("bool", "int"):
            value = args[0]
        else:
            operands = [endpoint(g, i) for i in args]
            nodes = [("bool" if type(v) is bool else "int", v) for v in operands]
            value = kernel.value_of([*nodes, (op, *range(len(nodes)))], [])
        g.memo[key] = value
    return g.memo[key]


def free(g, source, byte, end, scope):
    """Weaken a count only when refuting a question with arbitrary inputs."""
    put = g.put
    zero = put("int", 0)
    if end == zero:
        return zero
    # Fresh counterexample indices have nonnegative numeric identifiers.
    value = put("Int", -1-len(g.nodes))
    key = source, scope, byte
    positions = g.prefixes.get(key, ((zero, zero),))
    g.prefixes[key] = (*positions, (end, value))
    if not g.count_span:
        return value
    one = put("int", 1)

    def increments(at, count):
        total = zero
        for i in range(g.count_span):
            index = at if not i else put("+", at, put("int", i))
            hit = put("=", g.select(source, index, scope), byte)
            total = put("+", total, put("if", hit, one, zero))
            yield put("=", count, put("int", i+1)), total

    for at, prior in positions:
        delta, change = put("-", end, at), put("-", value, prior)
        g.rules.extend((
            put("=>", put(">=", delta, zero), put("and", put(">=", change, zero), put("<=", change, delta))),
            put("=>", put("<", delta, zero), put("and", put(">=", change, delta), put("<=", change, zero)))))
        for origin, length, amount in ((at, delta, change), (end, put("neg", delta), put("neg", change))):
            for test, total in increments(origin, length):
                g.rules.append(put("=>", test, put("=", amount, total)))
    return value


def reduced(g, source, byte, end, scope):
    """Cancel slice offsets and expand a one-byte step before relaxing it."""
    put = g.put

    def at(index):
        return prefix(g, source, byte, index, scope)

    op, *parts = g.nodes[end]
    if op == "if":
        test, a, b = parts
        return put("if", test, at(a), at(b))
    if op == "+":
        a, b = parts
        x, y = g.nodes[a], g.nodes[b]
        if y[0] == "-":
            # (offset + lo) + (hi - lo) = offset + hi
            if a == y[2]:
                return at(y[1])
            if x[0] == "+" and x[2] == y[2]:
                return at(put("+", x[1], y[1]))
        if y[0] == "if":
            return put("if", y[1], at(put("+", a, y[2])), at(put("+", a, y[3])))
        if y[0] == "+" and g.nodes[y[2]] == ("int", 1):
            return at(put("+", put("+", a, y[1]), y[2]))
        if y == ("int", 0):
            return at(a)
        if y == ("int", 1):
            item = g.select(source, a, scope)
            return put("+", at(a), put("if", put("=", item, byte), b, put("int", 0)))
    return free(g, source, byte, end, scope)


def prefix(g, source, byte, end, scope):
    key = "prefix", source, scope, byte, end
    if key not in g.memo:
        g.budget.use()
        build = actual if g.fixed is not None else reduced
        g.memo[key] = build(g, source, byte, end, scope)
    return g.memo[key]
