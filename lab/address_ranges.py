"""Count the range of an all(...) in addresses instead of slice indexes.

A contract reads src[i], the byte at start+i. Linked code reads an address
that it worked out in some other way. Let k be start+i and the contract
reads the byte at k, so every address that the code reads is an instance as
it stands. An index and its address differ by a constant. Either form holds
exactly when the other does.
"""

from . import replay_terms
from .machine_words import conjuncts


SPELLED = 32  # The most numbers in a range to write out one by one.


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


def arguments(ops, term):
    """The arguments that can mention an index. That includes arrays, such as two slices joined end to end."""
    return [arg for arg in operands(ops, term)[1]
            if ops.is_expr(arg) or ops is replay_terms and isinstance(arg, replay_terms.Array)]


def identity(ops, term):
    return id(term) if ops is replay_terms else term.get_id()


def visit(ops, term):
    """Each distinct part of an expression, from left to right."""
    todo, seen = [term], set()
    while todo:
        term = todo.pop()
        if (key := identity(ops, term)) not in seen:
            seen.add(key)
            yield term
            todo.extend(reversed(arguments(ops, term)))


def start(ops, address, index):
    """Return what is added to the index, or None if this is not such a sum."""
    if address.eq(index):
        return ops.IntVal(0)
    op, args = operands(ops, address)
    if op not in ("+", "-") or len(args) != 2:
        return None
    left, right = (any(index.eq(part) for part in visit(ops, arg)) for arg in args)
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
    inner = {part.args[0] for part in visit(ops, claim) if part.op in ("forall", "lambda")}
    return not any(part.op == "Int" and part.args[0] in inner for part in visit(ops, base))


def rebuild(claim, name, change):
    """Replace parts of a claim wherever the name of an index means the same, also where it describes an array."""
    seen = {}

    def again(term):
        if not isinstance(term, (replay_terms.Term, replay_terms.Array)):
            return term
        if id(term) not in seen:
            if term.op in ("forall", "lambda") and term.args[0] == name:
                result = term  # An inner range with an index of the same name.
            elif (result := change(term)) is None:
                args = [again(arg) for arg in term.args]
                result = (term if all(a is b for a, b in zip(args, term.args)) else
                          type(term)(term.ty, term.op, *args) if isinstance(term, replay_terms.Term) else
                          replay_terms.Array.expression(term.op, *args))
            seen[id(term)] = result
        return seen[id(term)]

    return again(claim)


def move(ops, claim, index, base):
    """Replace the index by index-base. A read at base+index is then at index."""
    if ops is not replay_terms:
        address = next(operands(ops, part)[1][1] for part in visit(ops, claim) if operands(ops, part)[0] == "read"
                       and (found := start(ops, operands(ops, part)[1][1], index)) is not None and found.eq(base))
        return ops.substitute(claim, (address, index), (index, index-base))

    def change(term):
        if index.eq(term):
            return index-base
        if term.op == "read" and (found := start(ops, term.args[1], index)) is not None:
            return type(term)(term.ty, "read", term.args[0], index if found.eq(base) else index-base+found)

    return rebuild(claim, index.args[0], change)


def outermost(ops, term):
    """Each all(...) in a claim, without those inside another one."""
    todo, seen = [term], set()
    while todo:
        term = todo.pop()
        if (key := identity(ops, term)) not in seen:
            seen.add(key)
            kind, _ = operands(ops, term)
            if kind == "forall" and (ops is replay_terms or term.is_forall()):
                yield term
            elif kind not in ("forall", "lambda"):
                todo.extend(arguments(ops, term))


def instance(ops, claim, value):
    """What all(...) says about one number."""
    if ops is not replay_terms:
        return ops.substitute_vars(claim.body(), value)
    name, body = claim.args
    return put(ops, body, ops.Int(name), value)


def put(ops, claim, index, value):
    """Replace the index of a range by a number, which must not mention an index of the claim itself."""
    if ops is not replay_terms:
        return ops.substitute(claim, (index, value))
    return rebuild(claim, index.args[0], lambda term: value if index.eq(term) else None)


def columns(ops, claim):
    """Split a claim about several places in every row into one for each place."""
    if operands(ops, claim)[0] == "forall" if ops is replay_terms else ops.is_quantifier(claim) and claim.is_forall():
        index = ops.Int(claim.args[0] if ops is replay_terms else claim.var_name(0))
        op, args = operands(ops, instance(ops, claim, index))
        if op == "=>" and len(parts := conjuncts(ops, args[1])) > 1:
            return [ops.ForAll(index, ops.Implies(args[0], part)) for part in parts]
    return [claim]


def places(ops, claim, index):
    """The few numbers in a range such as all(0,4,...), or None."""
    op, args = operands(ops, claim)
    both, limits = operands(ops, args[0]) if op == "=>" else (None, ())
    if both != "and" or len(limits) != 2:
        return None
    ends = []
    for limit, (op, turned) in zip(limits, (("<=", ">="), ("<", ">"))):
        way, sides = operands(ops, limit)
        sides = sides if way == op else sides[::-1] if way == turned else ()
        # The number comes first in the lower limit and last in the upper one.
        if len(sides) != 2 or not sides[len(ends) == 0].eq(index) or not ops.is_int_value(sides[len(ends)]):
            return None
        ends.append(sides[len(ends)].as_long())
    low, high = ends
    return range(low, high) if high-low <= SPELLED else None


class Addresses:
    """The term operations of a contract that reads linked memory."""

    linked = True

    def __init__(self, ops, *, spelled=False):
        self.ops = ops
        self.spelled = spelled  # Write a short range out in full. The compiler often unrolls its loop too.

    def __getattr__(self, name):
        return getattr(self.ops, name)

    def ForAll(self, index, claim):
        ops = self.ops
        if self.spelled and (found := places(ops, claim, index)) is not None:
            _, (_, body) = operands(ops, claim)
            return ops.And(*(put(ops, body, index, ops.IntVal(k)) for k in found)) if found else ops.BoolVal(True)
        for part in visit(ops, claim):
            op, args = operands(ops, part)
            if op == "read" and (base := start(ops, args[1], index)) is not None and fixed(ops, claim, base):
                return ops.ForAll(index, move(ops, claim, index, base))
        return ops.ForAll(index, claim)
