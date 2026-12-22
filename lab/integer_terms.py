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


def encode(questions, *, ranges=False):
    """A deterministic, topologically ordered DAG with the question at its root."""
    nodes, positions, shared = [], {}, {}
    variables = {} if ranges else []

    def visit(term):
        key = term.get_id()
        if key not in positions:
            node = describe(term)
            if node not in shared:
                if len(nodes) >= MAX_NODES:
                    raise Unsupported("integer question exceeds the node limit")
                shared[node] = len(nodes)
                nodes.append(node)
            positions[key] = shared[node]
        return positions[key]

    def describe(term):
        if ranges and z3.is_var(term) and z3.is_int(term):
            return ("bound", z3.get_var_index(term))
        if (ranges and z3.is_quantifier(term) and term.is_forall() and term.num_vars() == 1
                and term.var_sort(0) == z3.IntSort()):
            return ("forall", visit(term.body()))
        if not z3.is_app(term):
            raise Unsupported("quantified formula")
        ty = sort(term)
        kind = term.decl().kind()
        if z3.is_int_value(term):
            return ("int", term.as_long())
        if z3.is_true(term) or z3.is_false(term):
            return ("bool", z3.is_true(term))
        if kind == z3.Z3_OP_SELECT:
            array, index = term.children()
            if (ty != "Int" or not z3.is_int(index) or not z3.is_const(array)
                    or array.decl().kind() != z3.Z3_OP_UNINTERPRETED):
                raise Unsupported("expected a read from a named integer slice")
            node = ("read", str(array.decl().name()), visit(index))
            if ranges:
                variables["Array", node[1]] = array
            else:
                # Place this cell after any reads used to compute its index.
                variables.append(term)
            return node
        if kind == z3.Z3_OP_UNINTERPRETED and term.num_args() == 0:
            node = (ty, str(term.decl().name()))
            if ranges:
                variables[node] = term
            else:
                variables.append(term)
            return node
        if kind not in OPS:
            raise Unsupported(f"unsupported proof operation {term.decl().name()}")
        op, arity, expected = OPS[kind]
        items = term.children()
        if arity is not None and arity != len(items) or expected and any(sort(x) != expected for x in items):
            raise Unsupported(f"unexpected operands to {op}")
        return (op, *map(visit, items))

    visit(z3.And(*questions))
    return nodes, variables
