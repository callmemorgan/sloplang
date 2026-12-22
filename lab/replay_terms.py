"""Build the certificate's typed expression DAG with the standard library.

These operations only construct syntax. They cannot decide a proposition.
The integer kernel checks every answer on the reconstructed expressions.
"""

from .integer_kernel import MAX_NODES, Unsupported, value_of


class Term:
    __slots__ = ("ty", "op", "args")

    def __init__(self, ty, op, *args):
        self.ty, self.op, self.args = ty, op, args

    def sort(self):
        return self.ty

    def eq(self, other):
        # Skip redundant work only on structurally identical expressions.
        return self is other or (is_expr(other) and self.ty == other.ty and self.op == other.op
                                 and encode_value(self) == encode_value(other))

    def __bool__(self):
        raise TypeError("a symbolic term is not a truth value")

    def binary(self, op, other):
        other = term(other, self.ty)
        if self.ty != "Int" and op not in ("=", "!="):
            raise TypeError("expected integer operands")
        ty = "Bool" if op in ("=", "!=", "<", ">", "<=", ">=") else "Int"
        return Term(ty, op, self, other)

    def __eq__(self, other):
        return self.binary("=", other)

    def __ne__(self, other):
        return self.binary("!=", other)

    def __lt__(self, other):
        return self.binary("<", other)

    def __gt__(self, other):
        return self.binary(">", other)

    def __le__(self, other):
        return self.binary("<=", other)

    def __ge__(self, other):
        return self.binary(">=", other)

    def __neg__(self):
        return Term("Int", "neg", term(self, "Int"))

    def __add__(self, other):
        return self.binary("+", other)

    def __radd__(self, other):
        return term(other, "Int").binary("+", self)

    def __sub__(self, other):
        return self.binary("-", other)

    def __rsub__(self, other):
        return term(other, "Int").binary("-", self)

    def __mul__(self, other):
        return self.binary("*", other)

    def __rmul__(self, other):
        return term(other, "Int").binary("*", self)

    def __truediv__(self, other):
        return self.binary("div", other)

    def __mod__(self, other):
        return self.binary("mod", other)


def IntSort():
    return "Int"


class Array:
    """Array expressions have no equality operation in the proof language."""
    __slots__ = ("op", "args")
    __iter__ = None

    def __init__(self, name, domain, element):
        if not isinstance(name, str) or domain != "Int" or element != "Int":
            raise Unsupported("expected a named integer slice")
        self.op, self.args = "array", (name,)

    @classmethod
    def expression(cls, op, *args):
        result = cls.__new__(cls)
        result.op, result.args = op, args
        return result

    def __getitem__(self, index):
        if self.op == "array":
            return Term("Int", "read", self.args[0], term(index, "Int"))
        return Term("Int", "select", self, term(index, "Int"))


def K(domain, value):
    if domain != "Int":
        raise Unsupported("expected an integer index")
    return Array.expression("fill", term(value, "Int"))


def Store(array, index, value):
    if not isinstance(array, Array):
        raise Unsupported("expected an array to update")
    return Array.expression("store", array, term(index, "Int"), term(value, "Int"))


class Quantifier(Term):
    # Like Numeral, this subclass preserves the solver binding's order
    # for reflected equality against a plain Boolean expression.
    pass


class Numeral(Term):
    # Python gives a subclass priority in reflected comparisons. This
    # preserves the operand order of the certificate's original DAG.
    def as_long(self):
        return self.args[0]


def term(value, ty=None):
    if type(value) is int:
        value = IntVal(value)
    elif type(value) is bool:
        value = BoolVal(value)
    if not is_expr(value) or ty is not None and value.ty != ty:
        raise TypeError("wrong sort for a certificate expression")
    return value


def is_expr(value):
    return isinstance(value, Term)


def is_int(value):
    return is_expr(value) and value.ty == "Int"


def is_bool(value):
    return is_expr(value) and value.ty == "Bool"


def is_int_value(value):
    return isinstance(value, Numeral)


def is_true(value):
    return is_bool(value) and value.op == "bool" and value.args[0]


def is_false(value):
    return is_bool(value) and value.op == "bool" and not value.args[0]


def Ints(names):
    return tuple(Int(name) for name in names.split())


def Int(name):
    return Term("Int", "Int", name)


def Bools(names):
    return tuple(Bool(name) for name in names.split())


def Bool(name):
    return Term("Bool", "Bool", name)


def IntVal(value):
    if type(value) not in (int, str):
        raise TypeError("expected an integer numeral")
    return Numeral("Int", "int", int(value))


def BoolVal(value):
    if type(value) is not bool:
        raise TypeError("expected a Boolean literal")
    return Term("Bool", "bool", value)


def And(*items):
    return Term("Bool", "and", *(term(v, "Bool") for v in items))


def Or(*items):
    return Term("Bool", "or", *(term(v, "Bool") for v in items))


def Not(value):
    return Term("Bool", "not", term(value, "Bool"))


def Implies(test, claim):
    return Term("Bool", "=>", term(test, "Bool"), term(claim, "Bool"))


def Lambda(index, body):
    """A byte array defined by an expression at an arbitrary integer index."""
    index = term(index, "Int")
    if index.op != "Int":
        raise Unsupported("expected an integer binder")
    return Array.expression("lambda", index.args[0], term(body, "Int"))


def prefix(data, byte, end):
    if not isinstance(data, Array):
        raise Unsupported("expected an array of bytes")
    return Term("Int", "prefix", data, term(byte, "Int"), term(end, "Int"))


def ForAll(index, condition):
    index = term(index, "Int")
    if index.op != "Int":
        raise Unsupported("expected an integer binder")
    return Quantifier("Bool", "forall", index.args[0], term(condition, "Bool"))


def If(test, yes, no):
    if isinstance(yes, Array) and isinstance(no, Array):
        return Array.expression("array_if", term(test, "Bool"), yes, no)
    yes = term(yes)
    return Term(yes.ty, "if", term(test, "Bool"), yes, term(no, yes.ty))


def Abs(value):
    return If(value > 0, value, -value)


def trunc_div(left, right):
    return Term("Int", "quot", term(left, "Int"), term(right, "Int"))


def substitute(value, *pairs):
    """Simultaneously replace the inputs of a closed scalar expression."""
    mapping = {}
    for name, argument in pairs:
        if name.op not in ("Int", "Bool"):
            raise Unsupported("expected a formal argument")
        mapping[name.args[0]] = term(argument, name.ty)
    seen = {}

    def visit(item):
        if id(item) in seen:
            return seen[id(item)]
        if item.op in ("int", "bool"):
            result = item
        elif item.op in ("Int", "Bool"):
            if item.args[0] not in mapping:
                raise Unsupported("unbound name in a scalar function")
            result = term(mapping[item.args[0]], item.ty)
        elif item.op in ("forall", "read", "select", "prefix"):
            raise Unsupported("expected a scalar expression")
        else:
            result = Term(item.ty, item.op, *(visit(child) for child in item.args))
        seen[id(item)] = result
        return result

    # Each substitution returns its own expression object, even for a
    # lambda returning a formal directly. As in the solver, a later join
    # must not treat two such results as one unchanged local by identity.
    result = visit(value)
    return type(result)(result.ty, result.op, *result.args)


def simplify(value):
    """Evaluate a closed expression. Leave open expressions untouched."""
    nodes = encode_value(value)
    if any(row[0] in ("Int", "Bool", "read", "select", "forall", "prefix") for row in nodes):
        return value
    return term(value_of(nodes, []))


def encode(questions):
    return encode_value(And(*questions))


def encode_value(root):
    """Reproduce structural sharing and number nodes from left to right."""
    nodes, seen, positions = [], {}, {}

    def visit(item, binders=()):
        # The same subexpression can appear under different binders.
        # Index zero names the innermost one, as in the solver's tree.
        key = (id(item), binders)
        if key in seen:
            return seen[key]
        if item.op in ("forall", "lambda"):
            name, body = item.args
            node = (item.op, visit(body, (name, *binders)))
        elif item.op == "Int" and item.args[0] in binders:
            node = ("bound", binders.index(item.args[0]))
        elif item.op in ("int", "bool", "Int", "Bool", "array"):
            node = (item.op, *item.args)
        elif item.op == "read":
            node = ("read", item.args[0], visit(item.args[1], binders))
        else:
            node = (item.op, *(visit(arg, binders) for arg in item.args))
        if node not in positions:
            if len(nodes) >= MAX_NODES:
                raise Unsupported("integer question exceeds the node limit")
            positions[node] = len(nodes)
            nodes.append(node)
        seen[key] = positions[node]
        return seen[key]

    visit(term(root))
    return nodes
