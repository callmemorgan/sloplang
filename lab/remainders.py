"""Say how the remainders by one unknown number relate, so that a search never has to divide.

A cell's column is i % width. In the row above it is (i+len-width) % width,
which is the same number because len == width*height. Each division brings a
quotient and its product along, and a search tries to combine all of those.
So prove the few facts that matter once, and give every remainder a name.

Nothing here is taken for granted. Each fact goes through the integer kernel
with the definitions of the quotients, and a name can only lose information.
"""

from . import integer_kernel as kernel, replay_terms
from .address_ranges import visit
from .range_split import binds, names
from .replay_terms import And, If, Implies, IntVal, Term


SIMPLE = {"Int", "int", "+", "-", "=", "!=", "<", "<=", ">", ">=", "not"}
MOST = 24  # Different remainders in one question.


def divides(term):
    return term.op == "mod" and term.args[1].op != "int"


def unsettled(claim):
    """The unknown number that all the remainders in a claim divide by, or None."""
    found = {part.args[1].args[0]: part.args[1] for part in visit(replay_terms, claim) if divides(part) and part.args[1].op == "Int"}
    return next(iter(found.values())) if len(found) == 1 else None


def positive(facts, divisor, prove):
    """Whether the facts say so. That may take another number below this one, such as i < width."""
    plain = [(fact, names(replay_terms, fact)) for fact in facts if simple(fact)]
    near = set().union(*(about for _, about in plain if ("Int", divisor.args[0]) in about))
    return prove([fact for fact, about in plain if about <= near], divisor > 0)


def simple(fact):
    """Whether this only compares two sums."""
    return all(part.op in SIMPLE for part in visit(replay_terms, fact))


def related(facts, claim, prove, recorder=None):
    """The same facts and claim with equal remainders written the same way, and what else is known about them.

    prove(facts, claim) says whether the kernel accepts a proof. Returns None
    if there is no such remainder, or one that this cannot handle. A recorder
    gets each fact with its cases and each part with what it became.
    """
    if any(binds(replay_terms, term) for term in (*facts, claim)):
        return None  # A name could mean something else in there.
    parts = [part for term in (*facts, claim) for part in visit(replay_terms, term)]
    found = [part.args[1] for part in parts if divides(part)]
    if not found or any(divisor.op != "Int" for divisor in found) or any(
            part.op == "div" and part.args[1].op != "int" for part in parts):
        return None
    # Equal remainders by zero can differ here, so look at positive divisors only.
    if not all(positive(facts, divisor, prove) for divisor in {divisor.args[0]: divisor for divisor in found}.values()):
        return None
    terms = [*facts, claim]
    products = [fact for fact in facts if fact.op == "=" and any(
        side.op == "*" and all(arg.op == "Int" for arg in side.args) for side in fact.args)]
    values = {}
    for fact in products:
        for side, other in (fact.args, fact.args[::-1]):
            if side.op == "*" and other.op == "Int":
                values[other.args[0]] = side
    for fact in facts:
        if fact.op == "=" and all(side.op == "Int" for side in fact.args):
            for side, other in (fact.args, fact.args[::-1]):
                if side.args[0] in values and other.args[0] not in values:
                    values[other.args[0]] = values[side.args[0]]
                    products.append(fact)
    places = {}  # each dividend, with its divisor and what stands for the remainder
    notes, classes = [], {}  # (divisor, what is left of a dividend) -> the remainder that stands for it
    learned = {}

    def learn(claim, cases=(None,), *, note=True):
        """A fact about remainders by a positive number, with one proof for each case."""
        key = tuple(replay_terms.encode_value(claim))
        if key not in learned:
            learned[key] = all(prove([*products, *([] if case is None else [case])], claim) for case in cases)
            if learned[key] and note:
                notes.append(claim)
            if learned[key] and recorder is not None:
                recorder.append(("learn", products.copy(), claim, cases))
        return learned[key]

    def remainder(dividend, divisor):
        """What a remainder amounts to. A choice in a dividend becomes a choice of remainders."""
        choice = next((part for part in visit(replay_terms, dividend) if part.op == "if"), None) if polynomial(
            dividend, values) is None else None
        if choice is not None:
            test, *arms = choice.args
            yes, no = (remainder(rebuilt(dividend, {id(choice): arm}), divisor) for arm in arms)
            result = yes if yes is no else If(test, yes, no)
            if recorder is not None:
                recorder.append(("choice", dividend % divisor, choice, result))
            return result
        new = dividend % divisor
        total = polynomial(dividend, values)
        if total is None:
            return new
        name = divisor.args[0]
        rest = {key: n for key, n in total.items() if name not in key}
        group = name, frozenset(rest.items())
        if group not in classes:
            classes[group] = summed(rest) % divisor if rest else IntVal(0)
        known = classes[group]
        less = summed(rest)
        gap = quotients(dividend, {key: n for key, n in total.items() if key not in rest}, divisor, less)
        if rest and new.eq(known) or learn(Implies(divisor > 0, new == known), between(gap, 0, 0), note=False):
            places.setdefault((name, frozenset(total.items())), (dividend, divisor, known))
            return known
        return new

    def quotients(dividend, difference, divisor, other):
        """How often the divisor goes into one dividend more than into the other, less the obvious part."""
        name, extra = divisor.args[0], {}
        for key, n in difference.items():
            if name in key:
                left = list(key)
                left.remove(name)
                extra[tuple(left)] = n
        return Term("Int", "div", dividend, divisor)-Term("Int", "div", other, divisor)-summed(extra)

    def between(term, low, high):
        """Every value that a number can have, with one case for each value from low to high."""
        return [term < low, *(term == n for n in range(low, high+1)), term > high]

    now = {}

    def change(part):
        new = remainder(*part.args) if divides(part) else part
        if recorder is not None:
            recorder.append(("change", part, new))
        return new

    for term in terms:
        rebuilt(term, now, change)
    if len(classes) > MOST:
        return None
    for (name, _), (at, divisor, column) in places.items():
        # In a grid with rows of this width, a cell at or after the start is
        # in a row that also begins there, and one before the end of all rows
        # is in a row that ends by then.
        row, own = Term("Int", "div", at, divisor), at % divisor
        same = Implies(divisor > 0, own == column)

        def place(guard, says, cases):
            """Prove it about this very remainder, then about the one that stands for it."""
            guard = And(divisor > 0, guard)
            if learn(Implies(guard, says(own)), cases, note=own.eq(column)) and not own.eq(column):
                if prove([Implies(guard, says(own)), same], Implies(guard, says(column))):
                    notes.append(Implies(guard, says(column)))
                    if recorder is not None:
                        recorder.append(("learn", [Implies(guard, says(own)), same], Implies(guard, says(column)), (None,)))

        place(0 <= at, lambda column: column <= at, between(row, 0, 0))
        place(And(0 <= at, at < divisor), lambda column: column == at, between(row, 0, 0))
        place(divisor <= at, lambda column: divisor <= at-column, [row < 1, 1 <= row])
        ends = {tuple(sorted(arg.args[0] for arg in value.args)): end for end, value in reversed(values.items())}
        for factors, name_of_end in ends.items():
            if name in factors:
                end = replay_terms.Int(name_of_end)
                rows = replay_terms.Int(factors[1] if factors[0] == name else factors[0])
                place(at < end, lambda column, end=end: at-column+divisor <= end, [row < rows, rows <= row])
    groups = [(name, dict(rest), part) for (name, rest), part in classes.items()]
    for name, _, part in groups:
        if part.op == "mod":
            learn(Implies(part.args[1] > 0, And(0 <= part, part < part.args[1])))
    for name, rest, part in groups:
        for other_name, less, before in groups:
            step = {key: rest.get(key, 0)-less.get(key, 0) for key in rest.keys() | less.keys()}
            if name == other_name and part.op == "mod" and {key: n for key, n in step.items() if n} == {(): 1}:
                # This one comes right after the other. It is one more, or starts again.
                divisor = part.args[1]
                gap = quotients(part.args[0], {}, divisor, summed(less))
                learn(Implies(divisor > 0, part == If(before+1 == divisor, 0, before+1)), between(gap, 0, 1))
    *facts, claim = (now[id(term)] for term in terms)
    return [*facts, *notes], claim


def ordered(term):
    """Every part after the ones inside it."""
    todo, seen = [(term, False)], set()
    while todo:
        part, done = todo.pop()
        if done:
            yield part
        elif id(part) not in seen:
            seen.add(id(part))
            todo.append((part, True))
            todo.extend((arg, False) for arg in part.args if isinstance(arg, Term))


def rebuilt(term, now, change=lambda part: part):
    """The same expression with some parts replaced. That starts from the inside."""
    for part in ordered(term):
        if id(part) not in now:
            args = [now[id(arg)] if isinstance(arg, Term) else arg for arg in part.args]
            same = all(new is old for new, old in zip(args, part.args))
            now[id(part)] = change(part if same else type(part)(part.ty, part.op, *args))
    return now[id(term)]


def summed(total):
    """A term for a polynomial, the same one for equal sums."""
    out = None
    for key, n in sorted(total.items(), key=lambda item: (-len(item[0]), item[0])):
        term = IntVal(abs(n)) if not key else None
        for factor in key:
            term = replay_terms.Int(factor) if term is None else term*replay_terms.Int(factor)
        if key and abs(n) != 1:
            term = term*abs(n)
        out = (term if n > 0 else -term) if out is None else out+term if n > 0 else out-term
    return IntVal(0) if out is None else out


def polynomial(term, values):
    """A sum of products of names, as {names: factor}, or None for anything else."""
    if term.op == "int":
        return {(): term.args[0]} if term.args[0] else {}
    if term.op == "Int":
        if term.args[0] in values:
            return {tuple(sorted(arg.args[0] for arg in values[term.args[0]].args)): 1}
        return {(term.args[0],): 1}
    if term.op not in ("+", "-", "neg", "*"):
        return None
    sides = [polynomial(arg, values) for arg in term.args]
    if None in sides:
        return None
    total = {}
    if term.op == "*":
        for (a, m) in sides[0].items():
            for (b, n) in sides[1].items():
                key = tuple(sorted(a+b))
                total[key] = total.get(key, 0)+m*n
    else:
        for side, sign in zip(sides, (-1,) if term.op == "neg" else (1, 1 if term.op == "+" else -1)):
            for key, n in side.items():
                total[key] = total.get(key, 0)+sign*n
    return {key: n for key, n in total.items() if n}


def named(nodes):
    """Let each remainder by an unknown number be any integer at all, apart from what other facts say about it."""
    taken = {args[0] for op, *args in nodes if op in ("Int", "Bool")}
    out = []
    for i, node in enumerate(nodes):
        if node[0] == "mod" and nodes[node[2]][0] != "int":
            name = f"remainder_{i}"
            if name in taken:
                raise kernel.Unsupported("a name for a remainder is taken")
            node = "Int", name
        out.append(node)
    return out
