"""Read the verifier's typed scalar expressions without simplifying them."""

import z3

from .integer_kernel import MAX_NODES, Unsupported


# Each entry records operator, arity (None means variadic) and argument sort.
OPS = {
    z3.Z3_OP_AND: ("and", None, "Bool"), z3.Z3_OP_OR: ("or", None, "Bool"),
    z3.Z3_OP_NOT: ("not", 1, "Bool"), z3.Z3_OP_IMPLIES: ("=>", 2, "Bool"),
    z3.Z3_OP_ITE: ("if", 3, None), z3.Z3_OP_EQ: ("=", 2, None),
    z3.Z3_OP_DISTINCT: ("!=", 2, None),
    z3.Z3_OP_LE: ("<=", 2, "Int"), z3.Z3_OP_GE: (">=", 2, "Int"),
    z3.Z3_OP_LT: ("<", 2, "Int"), z3.Z3_OP_GT: (">", 2, "Int"),
    z3.Z3_OP_UMINUS: ("neg", 1, "Int"), z3.Z3_OP_ADD: ("+", 2, "Int"),
    z3.Z3_OP_SUB: ("-", 2, "Int"), z3.Z3_OP_MUL: ("*", 2, "Int"),
    z3.Z3_OP_IDIV: ("div", 2, "Int"), z3.Z3_OP_MOD: ("mod", 2, "Int"),
}


def sort(term):
    if z3.is_int(term):
        return "Int"
    if z3.is_bool(term):
        return "Bool"
    raise Unsupported("expected an integer or Boolean expression")


def encode(questions):
    """A deterministic, topologically ordered DAG with the question at its root."""
    nodes, variables, positions = [], [], {}

    def visit(term):
        key = term.get_id()
        if key in positions:
            return positions[key]
        if not z3.is_app(term):
            raise Unsupported("quantified formula")
        ty = sort(term)
        kind = term.decl().kind()
        if z3.is_int_value(term):
            node = ("int", term.as_long())
        elif z3.is_true(term) or z3.is_false(term):
            node = ("bool", z3.is_true(term))
        elif kind == z3.Z3_OP_SELECT:
            array, index = term.children()
            if (ty != "Int" or not z3.is_int(index) or not z3.is_const(array)
                    or array.decl().kind() != z3.Z3_OP_UNINTERPRETED):
                raise Unsupported("expected a read from a named integer slice")
            node = ("read", str(array.decl().name()), visit(index))
            # Place this cell after any reads used to compute its index.
            variables.append(term)
        elif kind == z3.Z3_OP_UNINTERPRETED and term.num_args() == 0:
            node = (ty, str(term.decl().name()))
            variables.append(term)
        elif kind in OPS:
            op, arity, expected = OPS[kind]
            items = term.children()
            if arity is not None and arity != len(items) or expected and any(sort(x) != expected for x in items):
                raise Unsupported(f"unexpected operands to {op}")
            node = (op, *map(visit, items))
        else:
            raise Unsupported(f"unsupported proof operation {term.decl().name()}")
        if len(nodes) >= MAX_NODES:
            raise Unsupported("integer question exceeds the node limit")
        positions[key] = len(nodes)
        nodes.append(node)
        return positions[key]

    visit(z3.And(*questions))
    return nodes, variables
