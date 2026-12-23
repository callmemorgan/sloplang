"""Count the range of an all(...) in addresses instead of slice indexes.

A contract reads src[i], the byte at start+i. Linked code reads an address
that it worked out in some other way. Let k be start+i and the contract
reads the byte at k, so every address that the code reads is an instance as
it stands. An index and its address differ by a constant. Either form holds
exactly when the other does.
"""

from . import replay_terms


def operands(ops, term):
    """The operator and arguments of an expression in either term language."""
    if ops is replay_terms:
        return term.op, term.args
    if ops.is_quantifier(term):
        return "forall", term.children()
    if not ops.is_app(term):
        return None, []  # The index of an inner range.
    if ops.is_select(term):
        return "read", term.children()
    from .integer_terms import OPS
    return OPS.get(term.decl().kind(), (None,))[0], term.children()


def visit(ops, term):
    """Each distinct part of an expression, from left to right."""
    todo, seen = [term], set()
    while todo:
        term = todo.pop()
        key = id(term) if ops is replay_terms else term.get_id()
        if key not in seen:
            seen.add(key)
            yield term
            todo.extend(arg for arg in reversed(operands(ops, term)[1]) if ops.is_expr(arg))


def start(ops, address, index):
    """Return what is added to the index, or None if this is not such a sum."""
    if address.eq(index):
        return ops.IntVal(0)
    op, args = operands(ops, address)
    if op not in ("+", "-") or len(args) != 2:
        return None
    left, right = (any(part.eq(index) for part in visit(ops, arg)) for arg in args)
    if left and not right and (rest := start(ops, args[0], index)) is not None:
        rest = None if ops.is_int_value(rest) and rest.as_long() == 0 else rest
        if op == "+":
            return args[1] if rest is None else rest+args[1]
        return -args[1] if rest is None else rest-args[1]
    if op == "+" and right and not left and (rest := start(ops, args[1], index)) is not None:
        return args[0] if ops.is_int_value(rest) and rest.as_long() == 0 else args[0]+rest
    return None


def fixed(ops, claim, base):
    """Does this offset keep its meaning outside the ranges inside the claim?"""
    if ops is not replay_terms:
        return all(ops.is_app(part) for part in visit(ops, base))
    inner = {part.args[0] for part in visit(ops, claim) if part.op == "forall"}
    return not any(part.op == "Int" and part.args[0] in inner for part in visit(ops, base))


def computed(ops, claim, index):
    """Does the index help to describe an array, such as two slices joined end to end?

    Without the solver such an array is no expression, and move() would miss
    the index inside it. The solver's substitution reaches everywhere.
    """
    if ops is not replay_terms:
        return False
    todo, seen = [(claim, False)], set()
    while todo:
        term, inside = todo.pop()
        if (key := (id(term), inside)) not in seen:
            seen.add(key)
            if inside and term.op == "Int" and term.args[0] == index.args[0]:
                return True
            todo.extend((arg, inside or isinstance(arg, replay_terms.Array)) for arg in term.args
                        if isinstance(arg, (replay_terms.Term, replay_terms.Array)))
    return False


def move(ops, claim, index, base):
    """Replace the index by index-base. A read at base+index is then at index."""
    if ops is not replay_terms:
        address = next(operands(ops, part)[1][1] for part in visit(ops, claim) if operands(ops, part)[0] == "read"
                       and (found := start(ops, operands(ops, part)[1][1], index)) is not None and found.eq(base))
        return ops.substitute(claim, (address, index), (index, index-base))
    seen = {}

    def rebuild(term):
        if id(term) not in seen:
            if term.op == "Int":
                result = index-base if term.args[0] == index.args[0] else term
            elif term.op == "forall" and term.args[0] == index.args[0]:
                result = term  # An inner range with an index of the same name.
            elif term.op == "read" and (found := start(ops, term.args[1], index)) is not None:
                result = type(term)(term.ty, "read", term.args[0], index if found.eq(base) else index-base+found)
            else:
                result = type(term)(term.ty, term.op, *(rebuild(a) if ops.is_expr(a) else a for a in term.args))
            seen[id(term)] = result
        return seen[id(term)]

    return rebuild(claim)


class Addresses:
    """The term operations of a contract that reads linked memory."""

    def __init__(self, ops):
        self.ops = ops

    def __getattr__(self, name):
        return getattr(self.ops, name)

    def ForAll(self, index, claim):
        ops = self.ops
        for part in visit(ops, claim) if not computed(ops, claim, index) else ():
            op, args = operands(ops, part)
            if op == "read" and (base := start(ops, args[1], index)) is not None and fixed(ops, claim, base):
                return ops.ForAll(index, move(ops, claim, index, base))
        return ops.ForAll(index, claim)
