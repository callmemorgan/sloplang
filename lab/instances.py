"""Settle a claim about a range by looking at one position of it.

A loop that fills a buffer has to show that a range fact still holds after one
more store. Z3 can take millions of steps for that, since it has to work out
which positions matter and then compares long sums with each other. Usually only
one position matters: the one where the claim would fail. So give it a name, say
what every known range means there, and look at the position of each store on its
own. What is left has no quantifiers.

The questions below assume no more than the original one. If all of them are
impossible, so is the original. Any other answer says nothing.
"""

MAX_STORES = 8
MAX_READS = 256


class Node:
    """A term with its parts, so that nobody has to ask Z3 for them twice."""

    __slots__ = ("term", "kind", "args", "quantified")


class Terms:
    """What is known about each term. Later questions share most of their terms with earlier ones."""

    def __init__(self, ops):
        self.ops = ops
        self.nodes = {}
        self.simple = {}
        self.arrays = {}
        self.seen = {}
        self.context = None

    def node(self, term):
        """The entry of a term. Keeping the term keeps its number."""
        if (found := self.nodes.get(term.get_id())) is not None:
            return found
        ops, todo = self.ops, [(term, None)]
        while todo:
            part, parts = todo.pop()
            if part.get_id() in self.nodes:
                continue
            if parts is None:
                app = ops.is_app(part)
                parts = part.children() if app else []
                todo.append((part, parts))
                todo.extend((other, None) for other in parts)
                continue
            node = self.nodes[part.get_id()] = Node()
            node.term, node.args = part, [self.nodes[other.get_id()] for other in parts]
            node.kind = part.decl().kind() if ops.is_app(part) else None
            node.quantified = ops.is_quantifier(part) or any(other.quantified for other in node.args)
        return self.nodes[term.get_id()]

    def fresh(self, sort, name, terms):
        """A new name that these terms do not have anywhere.

        Z3 numbers its new names in each context. A term from another one can
        already have the next.
        """
        todo = list(terms)
        while todo:
            term = todo.pop()
            if term.get_id() not in self.seen:
                self.seen[term.get_id()] = term  # Keeping the term keeps its number.
                todo.extend(term.children())
        while (found := self.ops.FreshConst(sort, name)).get_id() in self.seen:
            pass
        return found

    def inside(self, terms):
        """Every part outside a quantifier, once."""
        todo, seen = [self.node(term) for term in terms], {}
        while todo:
            node = todo.pop()
            if id(node) not in seen:
                seen[id(node)] = node
                todo.extend(node.args)
        return seen.values()

    def simplify(self, term):
        key = term.get_id()
        if key not in self.simple:
            self.simple[key] = term, self.ops.simplify(term, expand_select_store=True, expand_select_ite=True)
        return self.simple[key][1]

    def cells(self, fact):
        """The array in a fact about each of its elements on their own, or None."""
        ops, key = self.ops, fact.get_id()
        if key not in self.arrays:
            found = None
            if fact.is_forall() and fact.num_vars() == 1:
                reads = [node.term for node in self.inside([fact.body()]) if node.kind == ops.Z3_OP_SELECT]
                if len(reads) == 1 and ops.is_var(reads[0].arg(1)) and ops.is_const(reads[0].arg(0)):
                    found = reads[0].arg(0)
            self.arrays[key] = fact, found
        return self.arrays[key][1]

    def replace(self, term, rewrite):
        """Rewrite each quantifier that is asserted or denied as a whole, and leave the rest alone."""
        ops, seen = self.ops, {}

        def visit(node, positive):
            key = id(node), positive
            if key not in seen:
                seen[key] = build(node, positive)
            return seen[key]

        def build(node, positive):
            if ops.is_quantifier(node.term):
                return rewrite(node.term, positive)
            if not node.quantified:
                return node.term
            if node.kind == ops.Z3_OP_NOT:
                return ops.Not(visit(node.args[0], not positive))
            if node.kind == ops.Z3_OP_IMPLIES:
                return ops.Implies(visit(node.args[0], not positive), visit(node.args[1], positive))
            if node.kind in (ops.Z3_OP_AND, ops.Z3_OP_OR):
                parts = [visit(part, positive) for part in node.args]
                return ops.And(*parts) if node.kind == ops.Z3_OP_AND else ops.Or(*parts)
            return node.term

        return visit(self.node(term), True)


def questions(ops, facts, goal, terms=None):
    """Questions without quantifiers that cover every way for the facts and the goal to hold at once."""
    known = Terms(ops) if terms is None else terms
    places = []

    def name(claim, positive):
        # A range that fails does so somewhere. Call that place by a new name.
        if positive or not claim.is_forall():
            return claim
        found = [known.fresh(claim.var_sort(i), "place", (*facts, goal)) for i in range(claim.num_vars())]
        places.extend(found)
        return ops.substitute_vars(claim.body(), *reversed(found))

    goal = known.replace(goal, name)
    places = [place for place in places if ops.is_int(place)]
    plain, ranges, each = [], [], []
    for fact in (*facts, goal):
        # Whatever follows from a fact can stand in for it.
        if not known.node(fact).quantified:
            plain.append(fact)
        elif ops.is_quantifier(fact) and (array := known.cells(fact)) is not None:
            each.append((fact, array))
        else:
            ranges.append(fact)

    def at(place):
        def instance(claim, positive):
            if positive and claim.is_forall() and claim.num_vars() == 1 and claim.var_sort(0) == place.sort():
                return ops.substitute_vars(claim.body(), place)
            return claim
        return instance

    # A term that still has a quantifier in it goes away, which only assumes less.
    parts = [part for fact in ranges for place in places for part in conjuncts(ops, known.replace(fact, at(place)))]
    parts = plain + [part for part in parts if not known.node(part).quantified]
    place = places[0] if places else None
    spots = {}
    for node in known.inside(parts) if place is not None else ():
        if node.kind == ops.Z3_OP_STORE:
            spots.setdefault(node.args[1].term.get_id(), node.args[1].term)
        elif node.kind == ops.Z3_OP_ITE and node.args[0].kind == ops.Z3_OP_EQ and reads_at(ops, node.args[2], place):
            # Linked code compares an address with that of each store.
            left, right = (arg.term for arg in node.args[0].args)
            other = right if left.eq(place) else left if right.eq(place) else None
            if other is not None:
                spots.setdefault(other.get_id(), other)
    spots = [*spots.values()][:MAX_STORES]
    for spot in (*spots, None) if place is not None else (None,):
        for question in cases(ops, known, parts, place, spot, spots):
            question = [known.simplify(term) for term in question]
            reads = [node for node in known.inside(question) if node.kind == ops.Z3_OP_SELECT][:MAX_READS] if each else ()
            yield question + [ops.substitute_vars(fact.body(), read.args[1].term)
                              for fact, array in each for read in reads if read.args[0].term.eq(array)]


def reads_at(ops, node, place):
    """Whether a value comes from an array at this place, perhaps after other stores."""
    while node.kind == ops.Z3_OP_ITE:
        node = node.args[2]
    return node.kind == ops.Z3_OP_SELECT and node.args[1].term.eq(place)


def cases(ops, known, terms, place, spot, spots):
    """The question with the place at one spot, or elsewhere if there is none."""
    if place is None:
        yield terms
    elif spot is None:
        yield [*terms, *(place != other for other in spots)]
    elif any(node.term.eq(place) for node in known.inside([spot])):
        yield [*terms, place == spot]
    elif ops.is_mod(spot) and ops.is_int_value(spot.arg(1)) and spot.arg(1).as_long() > 0:
        # A sum that never wraps reads the same as the one in a contract.
        whole, size = spot.children()
        fits = ops.And(0 <= whole, whole < size)
        yield [*(ops.substitute(term, (spot, whole), (place, whole)) for term in terms), fits]
        yield [*terms, place == spot, ops.Not(fits)]
    else:
        yield [ops.substitute(term, (place, spot)) for term in terms]


def conjuncts(ops, term):
    if ops.is_and(term):
        return [part for child in term.children() for part in conjuncts(ops, child)]
    if ops.is_implies(term):
        return [ops.Implies(term.arg(0), part) for part in conjuncts(ops, term.arg(1))]
    return [term]


def linear(ops, terms, known=None):
    """Give a name to each product, quotient or remainder of two unknowns, and say a little about it.

    Z3 can search without end for the exact values. Whatever holds for every
    value that fits these facts also holds for the right one.
    """
    kinds = {ops.Z3_OP_MUL: "*", ops.Z3_OP_IDIV: "/", ops.Z3_OP_MOD: "%"}
    names, facts, remainders = [], [], []
    known = known or Terms(ops)
    for node in known.inside(terms):
        kind = kinds.get(node.kind)
        if (kind is None or kind == "*" and sum(part.kind != ops.Z3_OP_ANUM for part in node.args) < 2 or
                kind != "*" and node.args[1].kind == ops.Z3_OP_ANUM):
            continue
        term = node.term
        name = known.fresh(ops.IntSort(term.ctx), "value", terms)
        names.append((term, name))
        if kind == "*":
            continue
        n, d = term.children()
        if kind == "/":
            facts.append(ops.Implies(ops.And(d > 0, n >= 0), ops.And(0 <= name, name <= n)))
            continue
        facts.append(ops.Implies(d > 0, ops.And(0 <= name, name < d)))
        facts.append(ops.Implies(ops.And(0 <= n, n < d), name == n))
        for other, m in remainders:
            if m.arg(1).eq(d):
                facts.append(ops.Implies(n == m.arg(0), name == other))
                step = ops.simplify(n-m.arg(0))
                for one, two, by in ((other, name, step), (name, other, ops.simplify(-step))):
                    if ops.is_int_value(by) and by.as_long() == 1:
                        facts.append(ops.Implies(d > 0, two == ops.If(one+1 == d, 0, one+1)))
                facts.append(ops.Implies(ops.And(d > 0, ops.Or(n-m.arg(0) == d, m.arg(0)-n == d)), name == other))
        remainders.append((name, term))
    return [ops.substitute(term, *names) for term in (*terms, *facts)] if names else terms


def impossible(ops, facts, goal, limit, *, terms=None, context=None):
    """Whether the facts are known to rule out the goal."""
    terms = terms or Terms(ops)
    if terms.context not in (None, goal.ctx):
        terms = Terms(ops)  # Numbers of terms mean nothing in another context.
    terms.context = goal.ctx
    context = context or goal.ctx
    for question in questions(ops, facts, goal, terms):
        solver = ops.Then("simplify", "propagate-values", "solve-eqs", "elim-term-ite", "smt", ctx=context).solver()
        solver.set(random_seed=0, rlimit=limit)
        question = linear(ops, question, terms)
        solver.add(*(question if context is goal.ctx else [term.translate(context) for term in question]))
        if solver.check() != ops.unsat:
            return False
    return True
