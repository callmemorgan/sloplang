"""Ask Z3 again about a question that its quick first try left open.

Another way of asking can settle a question in fewer steps than the first
try took. The retries share a fresh context and a fixed step allowance.
"""

from functools import cache, reduce
from itertools import islice, product
import operator


# What all ways together can take in one function, as a multiple of the budget of
# the first try. A hopeless program must not take minutes.
FUNCTION = 400
RETRY_SEEDS = (1, 2, 3)
LOCAL_WORK = 1_000_000  # At most one extra local search per ordinary function.
# Where to try a fact about a range. That is at most this many places where the claim
# has to fail, indices that the question reads and choices of them for one fact.
PLACES, READS, CHOICES = 4, 16, 64
# Bits in a word, and in a product of two unknown words. A wide product is slow to
# search and the other ways do better there.
WIDEST, PRODUCT = 200, 24

OPPOSITE = {operator.le: operator.gt, operator.lt: operator.ge, operator.ge: operator.lt, operator.gt: operator.le}
MIRROR = {operator.le: operator.ge, operator.lt: operator.gt, operator.ge: operator.le, operator.gt: operator.lt,
          operator.eq: operator.eq}


@cache
def comparison_operations():
    import z3
    return {z3.Z3_OP_LE: operator.le, z3.Z3_OP_LT: operator.lt, z3.Z3_OP_GE: operator.ge, z3.Z3_OP_GT: operator.gt}


@cache
def word_operations():
    # These mean the same for integers and for words that are wide enough. Words here have a sign.
    import z3
    return {**comparison_operations(), z3.Z3_OP_AND: z3.And, z3.Z3_OP_OR: z3.Or,
            z3.Z3_OP_NOT: z3.Not, z3.Z3_OP_IMPLIES: z3.Implies,
            z3.Z3_OP_XOR: z3.Xor, z3.Z3_OP_ITE: z3.If, z3.Z3_OP_DISTINCT: z3.Distinct, z3.Z3_OP_EQ: operator.eq,
            z3.Z3_OP_UMINUS: operator.neg, z3.Z3_OP_ADD: lambda *x: reduce(operator.add, x),
            z3.Z3_OP_SUB: lambda *x: reduce(operator.sub, x), z3.Z3_OP_MUL: lambda *x: reduce(operator.mul, x),
            z3.Z3_OP_SELECT: z3.Select, z3.Z3_OP_STORE: z3.Store}


def settings(memory):
    return {"ways": [[way.__name__, times] for way, times in WAYS], "function": FUNCTION, "memory_mib": memory,
            "local_work": LOCAL_WORK, "retry_seeds": list(RETRY_SEEDS)}


def conjuncts(facts):
    """Take facts apart into claims that all have to hold."""
    import z3
    found, todo = [], list(reversed(facts))
    while todo:
        fact = todo.pop()
        denied = fact.arg(0) if z3.is_not(fact) else None
        if z3.is_and(fact):
            todo += reversed(fact.children())
        elif denied is not None and z3.is_or(denied):
            todo += [z3.Not(part) for part in reversed(denied.children())]
        elif denied is not None and z3.is_implies(denied):
            todo += [z3.Not(denied.arg(1)), denied.arg(0)]
        elif denied is not None and z3.is_not(denied):
            todo.append(denied.arg(0))
        else:
            found.append(fact)
    return found


def pieces(fact):
    """Each part of a term once, without what is inside a range."""
    import z3
    todo, seen = [fact], set()
    while todo:
        node = todo.pop()
        if node.get_id() not in seen:
            seen.add(node.get_id())
            yield node
            todo += [] if z3.is_quantifier(node) else reversed(node.children())


def quantified(fact):
    import z3
    return any(z3.is_quantifier(piece) for piece in pieces(fact))


def reads(fact):
    """The index of every read outside a range."""
    import z3
    return [piece.arg(1) for piece in pieces(fact) if z3.is_select(piece)]


def fits(pattern, term, found):
    """Compare two indices piece by piece. Note what each variable of a range stands for."""
    import z3
    if z3.is_var(pattern):
        return found.setdefault(z3.get_var_index(pattern), term).eq(term)
    if pattern.eq(term):
        return True
    return (z3.is_app(pattern) and z3.is_app(term) and pattern.num_args() == term.num_args() > 0 and pattern.decl() == term.decl()
            and all(fits(*pair, found) for pair in zip(pattern.children(), term.children())))


class Names:
    """Never reuse a name carried over from another solver context, even under a binder."""

    def __init__(self, facts):
        pending, self.used = list(facts), set()
        while pending:
            node = pending.pop()
            if node.get_id() not in self.used:
                self.used.add(node.get_id())
                pending.extend(node.children())

    def fresh(self, sort, prefix):
        # FreshConst uses the new context's counter. A translated declaration
        # can already have the same name and sort as its next choice.
        import z3
        while True:
            name = z3.FreshConst(sort, prefix)
            if name.get_id() not in self.used:
                return name


def opened(fact, places, holds=True, names=None):
    """Name the index where a claim about a range has to fail. Add each name to places."""
    import z3
    if names is None:
        names = Names([fact])
    if not holds and z3.is_eq(fact) and z3.is_bool(fact.arg(0)):
        # A Boolean result can disagree with all(..) in two ways. Only
        # the case where the range fails has a witness to name. Keep the
        # other universal intact, including the order of its binders.
        left, right = fact.children()
        for flag, claim in ((left, right), (right, left)):
            if z3.is_not(claim):
                flag, claim = z3.Not(flag), claim.arg(0)
            if z3.is_quantifier(claim) and claim.is_forall():
                one = opened(claim, places, False, names)
                return z3.And(z3.Implies(flag, one), z3.Implies(claim, flag))
    if z3.is_not(fact):
        return z3.Not(opened(fact.arg(0), places, not holds, names))
    if z3.is_and(fact) or z3.is_or(fact):
        return (z3.And if z3.is_and(fact) else z3.Or)(*(opened(part, places, holds, names) for part in fact.children()))
    if z3.is_implies(fact):
        return z3.Implies(opened(fact.arg(0), places, not holds, names), opened(fact.arg(1), places, holds, names))
    if holds or not z3.is_quantifier(fact) or not fact.is_forall():
        return fact
    indices = [names.fresh(fact.var_sort(k), "at") for k in range(fact.num_vars())]
    places += indices
    return opened(z3.substitute_vars(fact.body(), *reversed(indices)), places, holds, names)


def choices(fact, places, seen):
    """What the variables of a range can stand for."""
    count = fact.num_vars()
    for pattern in reads(fact.body()):
        for index in seen:
            found = {}
            if fits(pattern, index, found) and found.keys() == set(range(count)):
                yield tuple(found[k] for k in range(count))
    yield from product(places, repeat=count)


def placed(fact, places, seen, holds=True):
    """What a fact about ranges says at these places and reads. Each result follows from the fact."""
    import z3
    if z3.is_quantifier(fact) and fact.is_forall() and holds:
        # Bound the enumeration itself, even when most choices are duplicates.
        sorts = [fact.var_sort(i) for i in reversed(range(fact.num_vars()))]
        used = set()
        for chosen in islice(choices(fact, places, seen), CHOICES):
            key = tuple(term.get_id() for term in chosen)
            if key in used or any(term.sort() != sort for term, sort in zip(chosen, sorts)):
                continue
            used.add(key)
            body = z3.substitute_vars(fact.body(), *chosen)
            # A condition may itself compare ranges. Keep that whole
            # comparison even when no inner universal can be specialized.
            yield body
            if quantified(body):
                yield from placed(body, places, seen)
    elif z3.is_not(fact):
        yield from map(z3.Not, placed(fact.arg(0), places, seen, not holds))
    elif z3.is_and(fact) or z3.is_or(fact) or z3.is_implies(fact):
        make = word_operations()[fact.decl().kind()]
        inner = fact.children()
        for i, part in enumerate(inner):
            if quantified(part):
                for claim in placed(part, places, seen, holds != (i == 0 and z3.is_implies(fact))):
                    yield make(*inner[:i], claim, *inner[i+1:])


def bound(fact):
    """Read a comparison as a name, an order and the term that limits it, from both sides."""
    import z3
    denied = z3.is_not(fact)
    if denied:
        fact = fact.arg(0)
    if not z3.is_app(fact) or fact.num_args() != 2 or not z3.is_int(fact.arg(0)):
        return
    order = operator.eq if z3.is_eq(fact) and not denied else comparison_operations().get(fact.decl().kind())
    if order is None:
        return
    if denied:
        order = OPPOSITE[order]
    left, right = fact.children()
    yield left, order, right
    yield right, MIRROR[order], left


def constant(node):
    """Is this a number or a choice between numbers?"""
    import z3
    while z3.is_app_of(node, z3.Z3_OP_ITE) and z3.is_int_value(node.arg(1)):
        node = node.arg(2)
    return z3.is_int_value(node)


class Unfit(Exception):
    """This term has no exact form over words."""


class Words:
    """The same question over machine words that are wide enough for every value in it.

    The facts limit each integer, and so each result that the question computes
    from them. With room for all of these no operation wraps, so an integer and
    its word always agree. A fact that doesn't fit is left out. That can only
    leave more cases to rule out.
    """

    def __init__(self, facts):
        self.ctx = facts[0].ctx
        self.fresh = Names(facts).fresh
        self.facts = conjuncts(facts)
        self.spans, self.terms, self.names, self.questions = {}, {}, [], []
        self.limits, self.cells = {}, {}
        self.read_limits()
        kept = []
        for fact in self.facts:
            try:
                self.visit(fact, self.spans, self.span)
            except Unfit:
                continue
            kept.append(fact)
        most = max((abs(n) for span in self.spans.values() if span for n in span), default=0)
        # One bit for the sign and one to add a divisor while rounding.
        self.width = (2*most+1).bit_length()+1
        if self.width > WIDEST:
            raise Unfit
        for fact in kept:
            self.questions.append(self.visit(fact, self.terms, self.term))

    def read_limits(self):
        """Find the smallest and largest value of each integer and of the cells in each array."""
        import z3
        orders = []
        for fact in self.facts:
            if z3.is_quantifier(fact) and fact.is_forall() and fact.num_vars() == 1:
                # Only a claim about every index at all counts. The type of a slice makes one.
                for left, order, right in (row for part in conjuncts([fact.body()]) for row in bound(part)):
                    if (z3.is_select(left) and z3.is_const(left.arg(0)) and z3.is_var(left.arg(1))
                            and z3.is_int_value(right)):
                        self.limit(self.cells, left.arg(0), order, (right.as_long(),)*2)
            else:
                orders += [row for row in bound(fact) if z3.is_const(row[0]) and not z3.is_int_value(row[0])]
        # Numbers come first. After that, one name can limit the next.
        for left, order, right in orders:
            if z3.is_int_value(right):
                self.limit(self.limits, left, order, (right.as_long(),)*2)
        for _ in range(4):
            for left, order, right in orders:
                if None in self.limits.get(left.get_id(), (None, None)):
                    try:
                        span = self.visit(right, self.spans, self.span)
                    except Unfit:
                        continue
                    self.limit(self.limits, left, order, span, new=True)

    def limit(self, table, node, order, span, new=False):
        low, high = table.get(node.get_id(), (None, None))
        if order in (operator.ge, operator.gt, operator.eq) and not (new and low is not None):
            n = span[0]+(order is operator.gt)
            low = n if low is None else max(low, n)
        if order in (operator.le, operator.lt, operator.eq) and not (new and high is not None):
            n = span[1]-(order is operator.lt)
            high = n if high is None else min(high, n)
        table[node.get_id()] = low, high

    def visit(self, root, known, make):
        """Work through a term without recursion and visit each shared part once."""
        import z3
        todo = [root]
        while todo:
            node = todo[-1]
            if node.get_id() in known:
                todo.pop()
            elif not z3.is_app(node):
                raise Unfit
            elif parts := [part for part in node.children() if part.get_id() not in known]:
                todo += parts
            else:
                known[node.get_id()] = make(node)
                todo.pop()
        return known[root.get_id()]

    def taken(self, node):
        """The parts that this choice can give. A shift by n asks if n is 0, then if it is 1 and so on."""
        import z3

        def tested(node):
            """The two sides of a test for one number."""
            test = node.arg(0) if node.decl().kind() == z3.Z3_OP_ITE else None
            return test.children() if z3.is_eq(test) and z3.is_int_value(test.arg(1)) else (None, None)

        name, _ = tested(node)
        if name is None:
            return node.children()[1:]
        found, tried = [], set()
        low, high = self.spans[name.get_id()]
        while len(tried) <= max(high-low, 0):  # Facts that contradict each other can leave no number at all.
            other, n = tested(node)
            if other is None or not other.eq(name):
                return [*found, node]
            if low <= n.as_long() <= high and n.as_long() not in tried:
                tried.add(n.as_long())
                found.append(node.arg(1))
            node = node.arg(2)
        return found

    def span(self, node):
        """The smallest and largest value of an integer or of the cells in an array. Nothing else has any."""
        import z3
        kind = node.decl().kind()
        spans = [self.spans[part.get_id()] for part in node.children()]
        if z3.is_bv(node):
            if kind != z3.Z3_OP_INT2BV and any(span is not None for span in spans):
                raise Unfit  # A native word operation must keep its argument sorts.
            return None  # Linked code has words of its own. They stay as they are.
        if kind == z3.Z3_OP_BV2INT:
            return 0, 2**node.arg(0).size()-1
        if z3.is_bool(node):
            parts = node.children()
            if kind == z3.Z3_OP_XOR and len(parts) != 2:
                raise Unfit  # The Z3 Python constructor takes two operands.
            # Two arrays can differ in a cell that no word can name.
            if any(map(z3.is_array, parts)) or kind not in word_operations() and not all(map(z3.is_bv, parts)):
                raise Unfit
            return None
        if z3.is_int_value(node):
            return node.as_long(), node.as_long()
        if not spans:
            low, high = (self.cells if z3.is_array(node) else self.limits).get(node.get_id(), (None, None))
            if low is None or high is None:
                raise Unfit
            return low, high
        if kind == z3.Z3_OP_SELECT:
            return spans[0]
        if kind in (z3.Z3_OP_ITE, z3.Z3_OP_STORE):
            parts = self.taken(node) if kind == z3.Z3_OP_ITE else (node.arg(0), node.arg(2))
            spans = [self.spans[part.get_id()] for part in parts]
            return min(low for low, _ in spans), max(high for _, high in spans)
        if kind not in (z3.Z3_OP_UMINUS, z3.Z3_OP_ADD, z3.Z3_OP_SUB, z3.Z3_OP_MUL, z3.Z3_OP_IDIV, z3.Z3_OP_MOD):
            raise Unfit
        (low, high), *rest = spans
        if kind == z3.Z3_OP_UMINUS:
            return -high, -low
        for (a, b), part in zip(rest, node.children()[1:]):
            if kind == z3.Z3_OP_ADD:
                low, high = low+a, high+b
            elif kind == z3.Z3_OP_SUB:
                low, high = low-b, high-a
            elif kind == z3.Z3_OP_MUL and (constant(part) or constant(node.arg(0)) or sum(
                    max(abs(n) for n in span).bit_length() for span in ((low, high), (a, b))) <= PRODUCT):
                corners = low*a, low*b, high*a, high*b
                low, high = min(corners), max(corners)
            elif kind == z3.Z3_OP_IDIV and a > 0:
                low, high = min(low//a, low//b), max(high//a, high//b)
            elif kind == z3.Z3_OP_MOD and a > 0:
                low, high = (low, high) if 0 <= low and high < a else (0, b-1)
            else:
                raise Unfit
        return low, high

    def number(self, n):
        import z3
        return z3.BitVecVal(n, self.width, ctx=self.ctx)

    def term(self, node):
        import z3
        kind = node.decl().kind()
        if z3.is_int_value(node):
            return self.number(node.as_long())
        parts = [self.terms[part.get_id()] for part in node.children()]
        if kind == z3.Z3_OP_BV2INT:
            return z3.ZeroExt(self.width-node.arg(0).size(), *parts)
        if kind == z3.Z3_OP_INT2BV:
            wider = node.size()-self.width
            return z3.SignExt(wider, *parts) if wider > 0 else z3.Extract(node.size()-1, 0, *parts)
        if z3.is_bv(node):
            return node.decl()(*parts) if parts else node
        if kind in (z3.Z3_OP_MUL, z3.Z3_OP_IDIV, z3.Z3_OP_MOD) and len(parts) == 2:
            (left, right), (x, d) = node.children(), parts
            if kind == z3.Z3_OP_MUL:
                if constant(left):
                    x, right = d, left
                return self.each(right, lambda n: x*n) if constant(right) else x*d
            low, _ = self.spans[left.get_id()]
            remainder = kind == z3.Z3_OP_MOD
            return (self.each(right, lambda n: self.divide(low, remainder, x, n)) if constant(right) else
                    self.divide(low, remainder, x, d))
        if parts:
            word = word_operations().get(kind, node.decl())(*parts)
        elif z3.is_bool(node):
            return node
        else:
            sort = z3.BitVecSort(self.width, ctx=self.ctx)
            word = self.fresh(z3.ArraySort(sort, sort) if z3.is_array(node) else sort, "word")
            self.names.append((node, word))
        if kind == z3.Z3_OP_SELECT:
            self.names.append((node, word))
            # The fact that limits every cell has a quantifier, so it was left out.
            low, high = self.spans[node.get_id()]
            self.questions += [self.number(low) <= word, word <= self.number(high)]
        return word

    def each(self, node, make):
        """Work with every number that a choice can give. A shift by n is a choice between powers of two."""
        import z3
        if z3.is_int_value(node):
            return make(node.as_long())
        test, part, rest = node.children()
        return z3.If(self.terms[test.get_id()], self.each(part, make), self.each(rest, make))

    def divide(self, low, remainder, x, d):
        """Round down, as the integers do here. Only a branch that is never taken can divide by zero or less."""
        import z3
        if isinstance(d, int):
            if d <= 0:
                return self.number(0)
            if d & (d-1) == 0:
                return x & self.number(d-1) if remainder else x >> (d.bit_length()-1)
            d = self.number(d)
        if low >= 0:
            return z3.URem(x, d) if remainder else z3.UDiv(x, d)
        quotient = z3.If(x >= 0, z3.UDiv(x, d), -z3.UDiv(d-1-x, d))
        return x-quotient*d if remainder else quotient

    def example(self, model):
        """What the integers, Booleans and cells that the question names are in a model over words."""
        import z3
        for node, word in self.names:
            if not z3.is_array(node):
                yield node == model.eval(word, model_completion=True).as_signed_long()
        for name in model.decls():
            if name.arity() == 0 and name.range() == z3.BoolSort(self.ctx):
                yield name() == model[name]


def over_words(facts, points, logic, limit):
    """Search for bits instead of numbers. This settles most claims about bit operations."""
    import z3
    try:
        words = Words([*facts, *points])
    except Unfit:
        return z3.unknown, None
    # A zero rlimit means unlimited work. Leave some steps for checking
    # a candidate against the original integer constraints.
    confirm = limit//10
    if not confirm:
        return z3.unknown, None
    answer, model = run(z3.SolverFor("QF_AUFBV", ctx=words.ctx), words.questions, limit-confirm)
    if answer != z3.sat:
        return answer, model
    # Words don't have to meet the facts that were left out. With the numbers
    # settled it takes little to find the rest or to see that there is none.
    answer, model = for_logic([*facts, *words.example(model)], (), logic, confirm)
    return answer if answer == z3.sat else z3.unknown, model


def by_claims(facts, points, logic, limit, places=()):
    """Keep equality of identical range claims without solving their contents.

    Every original model assigns one truth value to each closed universal.
    Forgetting how it got that value can only add models. A refutation still
    proves the claim. A satisfying assignment tells us nothing.
    """
    import z3
    if not any(map(quantified, points)):
        return z3.unknown, None
    rows = [*facts, *points]
    names = Names(rows)
    claims = {q.get_id(): q for row in rows for q in pieces(row) if z3.is_quantifier(q) and q.is_forall()}
    if not claims or len(claims) > CHOICES:
        return z3.unknown, None
    pairs = [(q, names.fresh(q.sort(), "range")) for q in claims.values()]
    weaker = [z3.substitute(row, *pairs) for row in rows]
    # At the last step of a loop the arbitrary position may equal its
    # counter. If replacing one with the other gives the very same claim,
    # their truth values agree under that equality.
    flags = {q.get_id(): flag for q, flag in pairs}
    for a, b in product(places, repeat=2):
        if a.eq(b) or a.sort() != b.sort():
            continue
        for q, flag in pairs:
            other = z3.substitute(q, (a, b))
            if not q.eq(other) and other.get_id() in flags:
                weaker.append(z3.Implies(a == b, flag == flags[other.get_id()]))
    answer, _ = run(z3.SimpleSolver(ctx=facts[0].ctx), weaker, limit)
    return (z3.unsat if answer == z3.unsat else z3.unknown), None


def by_places(facts, points, logic, limit):
    """Use a fact about a range only where the claim has to fail and at indices that the question reads.

    This is quick, and it ends early once nothing new turns up. It can rule
    out every example but never confirm one that involves a range.
    """
    import z3
    solver = z3.SimpleSolver(ctx=facts[0].ctx)
    solver.set(auto_config=False, mbqi=False, pull_nested_quantifiers=True)
    return run(solver, [*facts, *points], limit)


def restart(facts, points, logic, limit, seed):
    """Try another fixed search order before changing the shape of the question."""
    import z3
    return run(z3.SolverFor(logic, ctx=facts[0].ctx), facts, limit, seed=seed)


def for_logic(facts, points, logic, limit):
    """Ask the full question again with the original seed and a larger limit."""
    import z3
    return run(z3.SolverFor(logic, ctx=facts[0].ctx), facts, limit)


def run(solver, facts, limit, *, seed=0):
    import z3
    if limit <= 0:
        return z3.unknown, None
    solver.set(rlimit=limit, random_seed=seed)
    solver.add(*facts)
    answer = solver.check()
    return answer, solver.model() if answer == z3.sat else None


def steps(context):
    """Everything that Z3 did in this context so far. Every computer gets the same number."""
    import z3
    solver = z3.SimpleSolver(ctx=context)
    solver.check()
    return solver.statistics().get_key_value("rlimit count")


# Each way with its limit, as a multiple of the budget of the first try. A step
# over words takes less time than the others. A wide question about bits can need
# many of them, but the quicker ways go first.
WAYS = (restart, 1), (by_claims, 1), (over_words, 30), (by_places, 30), (for_logic, 30), (over_words, 100)


def ask(facts, logic, limit, allowance, note=None):
    """Return an answer, an example for it, the steps that it took and why there is none."""
    import z3
    if allowance <= 0:
        return z3.unknown, None, 0, "function"
    if not WAYS:
        return z3.unknown, None, 0, "steps"
    context = z3.Context()
    facts = [fact.translate(context) for fact in facts]
    named, points = None, []
    reason, finished = "steps", set()
    tries = ((way, times, seed) for way, times in WAYS
             for seed in (RETRY_SEEDS if way is restart else (None,)))
    for way, times, seed in tries:
        spent = steps(context)
        if spent >= allowance:
            break
        if (way, seed) in finished:
            continue
        original = way in (for_logic, restart)
        if not original and named is None:
            places, names = [], Names(facts)
            named = [opened(fact, places, names=names) for fact in facts]
            # The newest facts come first, since the claim is the last one.
            seen = list({index.get_id(): index for fact in reversed(named) for index in reads(fact)}.values())[:READS]
            # A loop index may only appear as the endpoint of a slice.
            # Such a place is invisible to reads() under the inner binder.
            if len(places) < PLACES:
                ends = (term for fact in reversed(facts) for term in pieces(fact)
                        if z3.is_const(term) and z3.is_int(term) and not z3.is_int_value(term))
                places.extend({term.get_id(): term for term in islice(ends, READS)}.values())
            points = [claim for fact in named if quantified(fact)
                      for claim in islice(placed(fact, places[:PLACES], seen), CHOICES)]
        if note is not None:
            note()
        most = min(times*limit, allowance-spent)
        try:
            if way is restart:
                answer, model = restart(facts, points, logic, most, seed)
            elif way is by_claims:
                answer, model = way(named, points, logic, most, places[:PLACES])
            else:
                answer, model = way(facts if original else named, points, logic, most)
        except z3.Z3Exception as exc:
            if "out of memory" not in str(exc):
                raise
            reason = "memory"
        else:
            if answer != z3.unknown:
                return answer, model, steps(context), None
        if steps(context)-spent < (most-most//10 if way is over_words else most):
            finished.add((way, seed))  # It didn't end for lack of steps, so more of them won't help.
    spent = steps(context)
    return z3.unknown, None, spent, reason if spent < allowance else "function"
