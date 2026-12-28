"""Prove a claim about a range in two parts, at the last store and everywhere else.

After dst.set(i,x), an invariant such as all(0,i+1,|j| dst[j]==f(j)) has to hold
at i because of x and at every other index because it did before. In a single
question, a search first has to find that out. Both parts together say exactly
what the whole claim says, whatever the index of the store is.
"""

from . import replay_terms
from .address_ranges import operands


class Capture(Exception):
    """A name would mean something else after moving an expression. The claim stays in one piece then."""


def parts(ops, claim):
    """One or more claims that hold together exactly when this one does."""
    op, args = operands(ops, claim)
    if op == "=>":
        return [ops.Implies(args[0], part) for part in parts(ops, args[1])]
    if op == "and" and len(args) == 1:
        return parts(ops, args[0])
    opened = body_at(ops, claim)
    if opened is None:
        return [claim]
    index, body = opened
    head, sides = operands(ops, body)
    store = last_store(ops, body, index) if head == "=>" and not binds(ops, body) else None
    if store is None:
        return [claim]
    inside, rest = sides
    others = ops.Implies(ops.And(inside, index != store), before_store(ops, rest, index, store))
    return [ops.ForAll(index, others), put(ops, body, (index, store))]


def before_store(ops, claim, index, store):
    """Read what was there before a store at this place. Only right at any other index, and without inner ranges."""
    from .address_ranges import start, visit
    reads = []
    for part in visit(ops, claim):
        op, args = operands(ops, part)
        if op not in ("read", "select") or not hasattr(args[0], "sexpr" if ops is not replay_terms else "op"):
            continue  # A plain name, which nothing was stored in.
        stored = args[0].op == "store" if ops is replay_terms else ops.is_store(args[0])
        stored = stored and (args[0].args[1] if ops is replay_terms else args[0].arg(1)).eq(store)
        offset = start(ops, args[1], index) if stored else None
        if offset is not None and ops.is_int_value(offset) and offset.as_long() == 0:
            before = args[0].args[0] if ops is replay_terms else args[0].arg(0)
            reads.append((part, before[args[1]]))
    return swap(ops, claim, reads)


def already(ops, facts, claim):
    """What makes facts about ranges prove this claim about a range, or None. It can ask for more than needed."""
    wanted = ranged(ops, claim)
    if wanted is None:
        return None
    path, index, inside, rest = wanted
    ways = []
    for fact in facts:
        found = ranged(ops, fact)
        if found is None:
            continue
        guard, name, covered, same = found
        if mentions(ops, fact, name) or any(mentions(ops, term, index) for term in (path, guard)) or (
                not name.eq(index) and any(mentions(ops, term, index) for term in (covered, same))):
            continue  # This index must not mean anything outside the claim.
        if put(ops, same, (name, index)).eq(rest):
            ways.append(ops.And(guard, put(ops, covered, (name, index))))
    if not ways:
        return None
    return ops.Implies(path, ops.ForAll(index, ops.Implies(inside, ops.Or(*ways) if len(ways) > 1 else ways[0])))


def ranged(ops, claim):
    """Split path ==> all indices with this guard ==> body into its four parts, if it has that form."""
    path = []
    while True:
        op, args = operands(ops, claim)
        if op == "=>":
            path.append(args[0])
            claim = args[1]
        elif op == "and" and len(args) == 1:
            claim, = args
        else:
            break
    opened = body_at(ops, claim)
    if opened is None:
        return None
    index, body = opened
    head, sides = operands(ops, body)
    return (ops.And(*path), index, *sides) if head == "=>" else None


def body_at(ops, claim):
    """The index of a claim about all indices, and what the claim says about it."""
    op, args = operands(ops, claim)
    if op != "forall":
        return None
    if ops is replay_terms:
        name, body = args
        return ops.Int(name), body
    if claim.num_vars() != 1:
        return None
    index = ops.Int(claim.var_name(0))
    return index, ops.substitute_vars(claim.body(), index)


def names(ops, term):
    """Every unknown in a term, the index of a range included."""
    from .address_ranges import visit
    if ops is replay_terms:
        return {(part.op, part.args[0]) for part in visit(ops, term) if part.op in ("Int", "Bool", "array")}
    return {part.decl().name() for part in visit(ops, term)
            if ops.is_const(part) and part.decl().kind() == ops.Z3_OP_UNINTERPRETED}


def last_store(ops, body, index):
    """Where a value in this claim was stored last, if that does not depend on the index."""
    todo, seen, found = [body], set(), []
    while todo:
        term = todo.pop()
        key = id(term) if ops is replay_terms else term.get_id()
        if key in seen:
            continue
        seen.add(key)
        if ops is replay_terms:
            if term.op in ("forall", "lambda", "fill"):
                continue
            if term.op == "store":
                found.append(term.args[1])
            todo.extend(part for part in term.args if hasattr(part, "op"))
        elif ops.is_app(term):
            if ops.is_store(term):
                found.append(term.arg(1))
            todo.extend(term.children())
    if len(found) != 1 or mentions(ops, found[0], index):
        return None
    return found[0]


def mentions(ops, term, index):
    """Whether a name occurs anywhere in an expression, other than as the index of an inner range."""
    if ops is replay_terms:
        return any(part.op == index.op and part.args == index.args for part in inside(term, index))
    from .address_ranges import visit
    return any(part.eq(index) for part in visit(ops, term))


def inside(term, index=None):
    """Every part of an expression, those of arrays included. Skip ranges with an index of this name."""
    todo, seen = [term], set()
    while todo:
        part = todo.pop()
        if id(part) in seen:
            continue
        seen.add(id(part))
        yield part
        if index is None or part.op not in BINDERS or index.op != "Int" or part.args[0] != index.args[0]:
            todo.extend(arg for arg in part.args if hasattr(arg, "op"))


BINDERS = "forall", "lambda"


def together(ops, facts, condition):
    """Separate nested ranges so their counterexamples do not feed each other."""
    from .machine_words import conjuncts
    from .address_ranges import visit

    def ranges(term):
        if ops is replay_terms:
            return [part.args[1] for part in inside(term) if part.op == "forall"]
        return [part.body() for part in visit(ops, term) if ops.is_quantifier(part) and part.is_forall()]

    def separate(parts):
        if not 2 <= len(parts) <= 12:
            return False
        groups = [ranges(part) for part in parts]
        return sum(map(bool, groups)) >= 2 and any(ranges(body) for group in groups for body in group)

    def arrays(term):
        if ops is replay_terms:
            return {item.args[0] for item in inside(term) if item.op in ("read", "array")}
        return {item.decl().name() for item in visit(ops, term) if ops.is_const(item) and ops.is_array(item)}

    goal = condition
    path = []
    while (parts := operands(ops, condition))[0] == "=>":
        guard, condition = parts[1]
        path.append(guard)
    claims = conjuncts(ops, condition)
    if separate(claims):
        return [[*facts, *path, ops.Not(part)] for part in claims]
    # A conditional promise from a call can relate two large sets of
    # ranges. First prove every premise on the path to that call. Only
    # then can the result stand alone under that same path guard.
    for i in reversed(range(len(facts))):
        op, args = operands(ops, facts[i])
        if op != "=>":
            continue
        guard, promise = args
        op, args = operands(ops, promise)
        if op != "=>":
            continue
        premise, result = args
        parts = conjuncts(ops, premise)
        if separate(parts) and ranges(result):
            rest = [ops.Implies(guard, result), *facts[i+1:], ops.Not(goal)]
            needed = arrays(ops.And(*rest))
            keep = [fact for fact in facts[:i] if arrays(fact) <= needed]
            return [[*facts[:i], guard, ops.Not(part)] for part in parts] + [[*keep, *rest]]
    return []


def product_cases(ops, facts, condition):
    """Separate empty ranges from ranges where a read can name a common factor.

    A caller may multiply the length by x while a helper uses the first
    element. The product rules can share monomials when equality is known
    before building the arithmetic problem. Never assume that equality, or
    that the slice is nonempty. Ask about every case of the same violation.
    """
    from .address_ranges import arguments, identity

    def kind(term):
        if ops is replay_terms:
            return term.op
        if ops.is_int_value(term):
            return "int"
        if ops.is_const(term) and ops.is_int(term):
            return "Int"
        if ops.is_select(term) and not ops.is_const(term.arg(0)):
            return "select"  # A computed array has no single name.
        return operands(ops, term)[0]

    violation = ops.Not(condition)
    scalar = cell = None
    todo, seen = [*facts, condition], set()
    while todo:
        part = todo.pop()
        key = identity(ops, part)
        if key in seen:
            continue
        seen.add(key)
        op, args = operands(ops, part)
        if op in BINDERS:
            continue
        if op == "*" and len(args) == 2:
            left, right = args
            if kind(left) == "read":
                left, right = right, left
            if kind(right) == "read" and kind(left) != "int":
                cell = left, right
            elif kind(right) == "Int" and kind(left) != "int":
                scalar = left, right
            if cell and scalar:
                length, element = cell
                other, factor = scalar
                if length.eq(factor):
                    factor = other
                empty, same = length == 0, element == factor
                return [[*facts, empty, violation],
                        [*facts, ops.Not(empty), same, violation],
                        [*facts, ops.Not(empty), ops.Not(same), violation]]
        todo.extend(arguments(ops, part))
    return []


def binds(ops, term):
    """Whether there is a range, or an array given by a formula, inside this expression."""
    if ops is replay_terms:
        return any(part.op in BINDERS for part in inside(term))
    from .address_ranges import visit
    return any(ops.is_quantifier(part) for part in visit(ops, term))


def put(ops, term, *pairs):
    """Replace names in an expression, all at once. Nothing else changes, not even the order of a sum."""
    if ops is not replay_terms:
        return ops.substitute(term, *pairs)
    return rebuilt(term, {}, {(name.op, name.args[0]): value for name, value in pairs})


def swap(ops, term, pairs):
    """Replace whole parts of an expression."""
    if ops is not replay_terms:
        return ops.substitute(term, *pairs) if pairs else term
    return rebuilt(term, {id(old): new for old, new in pairs}, {})


def rebuilt(term, seen, values):
    swaps = bool(seen)

    def visit(term):
        if id(term) not in seen:
            seen[id(term)] = build(term)
        return seen[id(term)]

    def build(term):
        if term.op in ("Int", "Bool"):
            return values.get((term.op, term.args[0]), term)
        if term.op in ("int", "bool", "array"):
            return term
        if term.op in BINDERS:
            index, body = replay_terms.Int(term.args[0]), term.args[1]
            used = {key: value for key, value in values.items()
                    if key != ("Int", term.args[0]) and mentions(replay_terms, body, replay_terms.Term(key[0], *key))}
            if swaps or any(mentions(replay_terms, value, index) for value in used.values()):
                raise Capture
            if not used:
                return term
            body = rebuilt(body, {}, used)
            return (replay_terms.Array.expression(term.op, term.args[0], body) if isinstance(term, replay_terms.Array) else
                    type(term)(term.ty, term.op, term.args[0], body))
        args = [visit(part) if hasattr(part, "op") else part for part in term.args]
        if all(new is old for new, old in zip(args, term.args)):
            return term
        if isinstance(term, replay_terms.Array):
            return replay_terms.Array.expression(term.op, *args)
        return type(term)(term.ty, term.op, *args)

    return visit(term)


def questions(ops, facts, condition):
    """See pieces(). A claim stays whole if any of its names could get mixed up with another."""
    try:
        wanted = ranged(ops, condition)
        if wanted is None or any(mentions(ops, term, wanted[1]) for term in (condition, *facts)):
            return []
        return [*pieces(ops, facts, condition)]
    except Capture:
        return []


def pieces(ops, facts, condition):
    """The facts and the opposite of each part, or nothing if the claim has only one.

    A fact like path ==> x==e lets e stand for x if the claim is about that
    path. Equal sums then look the same as well. Whatever meets the original
    facts and breaks the claim also meets these and breaks one of the parts.

    If a fact says the same thing about other indices, one question remains:
    whether it covers all of these. Two long, equal bodies then do not matter.
    """
    known = already(ops, facts, condition)
    if known is not None:
        # Only bounds are left to compare. A fact with any other name in it is
        # a distraction, and leaving it out cannot make a wrong claim pass.
        about = names(ops, known)
        yield [*(fact for fact in facts if names(ops, fact) <= about), ops.Not(known)]
        return
    claims = parts(ops, condition)
    if len(claims) < 2:
        return
    kept = already(ops, facts, claims[0])
    if kept is not None:
        claims = [kept, *claims[1:]]
    op, args = operands(ops, condition)
    path = args[0] if op == "=>" else None
    values, others = {}, []
    for fact in facts:
        found = definition(ops, fact, path)
        if found is None or found[0].args[0] in values if ops is replay_terms else found is None or found[0].decl().name() in values:
            others.append(fact)
            continue
        name, value = found
        value = put(ops, value, *values.values())
        if mentions(ops, value, name):
            others.append(fact)
            continue
        key = name.args[0] if ops is replay_terms else name.decl().name()
        values = {old: (known, put(ops, to, (name, value))) for old, (known, to) in values.items()}
        values[key] = name, value
    for claim in claims:
        yield [put(ops, term, *values.values()) if values else term for term in (*others, ops.Not(claim))]


def linked(claim, ranges, facts):
    """See smaller(). No fact may be about the index, since that stands for any number at all."""
    wanted = ranged(replay_terms, claim)
    if wanted is None or binds(replay_terms, replay_terms.And(*wanted[2:])) or any(
            mentions(replay_terms, term, wanted[1]) for term in (wanted[0], *ranges, *facts)):
        return None
    try:
        return smaller(claim, ranges)
    except Capture:
        return None


def smaller(claim, ranges):
    """Smaller claims that together imply one about linked memory, or None if this does not help.

    There a store at p leaves a choice behind, `if address==p then new else old`.
    Every index but one gets the old byte. What the ranges say about that is
    usually the claim itself, and only the bounds remain. Otherwise it says
    much the same, so take what they say about this index as facts.
    """
    ops = replay_terms
    path, index, inside, rest = ranged(ops, claim)
    known = already(ops, ranges, claim)
    if known is not None:
        return [ops.Implies(path, known.args[1].args[1])]
    found = choice(rest, index)
    if found is not None:
        term, place = found
        _, new, old = term.args
        at = put(ops, ops.Implies(inside, swap(ops, rest, [(term, new)])), (index, place))
        others = ops.Implies(path, ops.ForAll(index, ops.Implies(ops.And(inside, index != place),
                                                                 swap(ops, rest, [(term, old)]))))
        return [ops.Implies(path, at), *smaller(others, ranges)]
    here = []
    for fact in ranges:
        about = ranged(ops, fact)
        if about is not None:
            guard, name, covered, says = about
            here.append(ops.Implies(ops.And(guard, put(ops, covered, (name, index))), put(ops, says, (name, index))))
    return [ops.Implies(ops.And(path, inside, *here), rest)]


def choice(claim, index):
    """The first choice that one index alone decides, and that index."""
    from .address_ranges import start, visit
    ops = replay_terms
    for part in visit(ops, claim):
        if part.op != "if" or part.args[0].op != "=" or part.ty != "Int":
            continue
        for address, target in (part.args[0].args, part.args[0].args[::-1]):
            if ops.is_int(address) and not mentions(ops, target, index):
                offset = start(ops, address, index)
                if offset is not None and not mentions(ops, offset, index):
                    return part, target-offset
    return None


def definition(ops, fact, path):
    """The name and value that a fact gives on this path, or None."""
    op, args = operands(ops, fact)
    if op == "=>" and path is not None and args[0].eq(path):
        fact = args[1]
        op, args = operands(ops, fact)
    while op == "and" and len(args) == 1:
        fact, = args
        op, args = operands(ops, fact)
    if op != "=" or not ops.is_int(args[0]):
        return None
    name = args[0]
    if name.op != "Int" if ops is replay_terms else not ops.is_const(name) or name.decl().kind() != ops.Z3_OP_UNINTERPRETED:
        return None
    return name, args[1]
