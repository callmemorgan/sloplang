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

    def put(node):
        if node not in shared:
            if len(nodes) >= MAX_NODES:
                raise Unsupported("integer question exceeds the node limit")
            shared[node] = len(nodes)
            nodes.append(node)
        return shared[node]

    def visit(term):
        key = term.get_id()
        if key not in positions:
            positions[key] = put(describe(term))
        return positions[key]

    def describe(term):
        if ranges and z3.is_var(term) and z3.is_int(term):
            return ("bound", z3.get_var_index(term))
        if (ranges and z3.is_quantifier(term) and term.num_vars() == 1
                and term.var_sort(0) == z3.IntSort()):
            if term.is_forall():
                return ("forall", visit(term.body()))
            if term.is_lambda() and z3.is_int(term.body()):
                return ("lambda", visit(term.body()))
        if not z3.is_app(term):
            raise Unsupported("quantified formula")
        kind = term.decl().kind()
        if ranges and z3.is_array(term):
            if term.domain() != z3.IntSort() or term.range() != z3.IntSort():
                raise Unsupported("expected an integer array")
            if kind == z3.Z3_OP_UNINTERPRETED and not term.num_args():
                name = str(term.decl().name())
                variables["Array", name] = term
                return ("array", name)
            if kind == z3.Z3_OP_CONST_ARRAY:
                return ("fill", visit(term.arg(0)))
            if kind == z3.Z3_OP_STORE:
                return ("store", *map(visit, term.children()))
            if kind == z3.Z3_OP_ITE:
                return ("array_if", *map(visit, term.children()))
            raise Unsupported("unsupported array expression")
        ty = sort(term)
        if z3.is_int_value(term):
            return ("int", term.as_long())
        if z3.is_true(term) or z3.is_false(term):
            return ("bool", z3.is_true(term))
        if kind == z3.Z3_OP_ITE and ty == "Int" and z3.is_app_of(term.arg(1), z3.Z3_OP_IDIV):
            # Recognize only the exact truncation equation from the
            # verifier. The two absolute values alone do not fix its sign.
            left, right = term.arg(1).children()
            if z3.is_app_of(left, z3.Z3_OP_ITE) and z3.is_app_of(right, z3.Z3_OP_ITE):
                from .contracts import truncating_division
                x, d = left.arg(1), right.arg(1)
                if term.eq(truncating_division(z3, x, d)[0]):
                    return ("quot", visit(x), visit(d))
        if kind == z3.Z3_OP_SELECT:
            array, index = term.children()
            if ty != "Int" or not z3.is_int(index):
                raise Unsupported("expected an integer slice and index")
            if not z3.is_const(array) or array.decl().kind() != z3.Z3_OP_UNINTERPRETED:
                if ranges:
                    return ("select", visit(array), visit(index))
                raise Unsupported("expected a read from a named integer slice")
            node = ("read", str(array.decl().name()), visit(index))
            if ranges:
                variables["Array", node[1]] = array
            else:
                # Place this cell after any reads used to compute its index.
                variables.append(term)
            return node
        if (ranges and kind == z3.Z3_OP_UNINTERPRETED and term.num_args() == 3
                and term.decl().name() == "byte_prefix" and ty == "Int"
                and z3.is_array(term.arg(0)) and z3.is_int(term.arg(1)) and z3.is_int(term.arg(2))):
            return ("prefix", *map(visit, term.children()))
        if kind == z3.Z3_OP_UNINTERPRETED and term.num_args() == 0:
            node = (ty, str(term.decl().name()))
            if ranges:
                variables[node] = term
            else:
                variables.append(term)
            return node
        unknown = kind == z3.Z3_OP_UNINTERPRETED and term.num_args() == 1 and z3.is_int(term.arg(0))
        if ranges and unknown and ty == "Bool":
            # The kernel keeps the bits of a word in an array. Bit k is on if cell k is positive.
            name, k = str(term.decl().name()), z3.Int("k")
            variables["Array", name] = z3.Lambda(k, z3.If(term.decl()(k), z3.IntVal(1), z3.IntVal(0)))
            return (">", put(("read", name, visit(term.arg(0)))), put(("int", 0)))
        if kind not in OPS:
            raise Unsupported(f"unsupported proof operation {term.decl().name()}")
        op, arity, expected = OPS[kind]
        items = term.children()
        if any(z3.is_array(x) for x in items):
            raise Unsupported("array values can only be selected")
        if arity is not None and arity != len(items) or expected and any(sort(x) != expected for x in items):
            raise Unsupported(f"unexpected operands to {op}")
        return (op, *map(visit, items))

    visit(z3.And(*questions))
    return nodes, variables
