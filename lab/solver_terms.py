"""Build the verifier's common, already typed expressions with Z3's constructors.

Keep Z3's normal coercions for all other operands. These wrappers are local to
the source prover. They do not change Z3, the solver strategy or any limits.
"""

import z3

ONE, PAIR = z3.Ast * 1, z3.Ast * 2
LIMIT = 1024
ARITHMETIC = {"+": z3.Z3_mk_add, "-": z3.Z3_mk_sub, "*": z3.Z3_mk_mul}


def repeated(make):
    """Remember short, pure operations only. Pin the arguments along with
    the result so Z3 cannot recycle a cached operand's address.
    """
    def apply(self, *args, **kwargs):
        if kwargs:
            return make(self, *args, **kwargs)
        if len(args) == 1 and isinstance(args[0], z3.AstRef):
            key = make, args[0].ast.value
        elif len(args) == 2 and isinstance(args[0], z3.AstRef) and isinstance(args[1], z3.AstRef):
            key = make, args[0].ast.value, args[1].ast.value
        elif len(args) == 3 and isinstance(args[1], z3.AstRef) and isinstance(args[2], z3.AstRef):
            if isinstance(args[0], z3.AstRef):
                key = make, args[0].ast.value, args[1].ast.value, args[2].ast.value
            elif type(args[0]) is str or callable(args[0]):
                key = make, args[0], args[1].ast.value, args[2].ast.value
            else:
                return make(self, *args)
        else:
            return make(self, *args)
        if key in self.built:
            # Merge distinguishes a shared binding from two expressions
            # with the same value. Only share the Z3 AST, never its wrapper.
            term = self.built[key][0]
            return type(term)(term.ast, term.ctx)
        term = make(self, *args)
        if len(self.built) < LIMIT and isinstance(term, z3.ExprRef):
            self.built[key] = term, args
        return term
    return apply


# Use the exact class. A Z3 lambda is a QuantifierRef, which inherits from
# BoolRef even when the expression denotes an array.
def connective(make, fallback):
    def apply(self, *args):
        if len(args) == 1 and type(args[0]) is z3.BoolRef:
            a = args[0]
            return z3.BoolRef(make(a.ctx.ref(), 1, ONE(a.ast)), a.ctx)
        if len(args) == 2:
            a, b = args
            if type(a) is z3.BoolRef and type(b) is z3.BoolRef and a.ctx is b.ctx:
                return z3.BoolRef(make(a.ctx.ref(), 2, PAIR(a.ast, b.ast)), a.ctx)
            return fallback(a, b)
        terms = args[0] if len(args) == 1 and type(args[0]) in (list, tuple) else args
        if terms and type(terms[0]) is z3.BoolRef:
            ctx = terms[0].ctx
            if all(type(t) is z3.BoolRef and t.ctx is ctx for t in terms):
                data = (z3.Ast * len(terms))(*(t.ast for t in terms))
                return z3.BoolRef(make(ctx.ref(), len(terms), data), ctx)
        return fallback(*args)
    return apply


class Terms:
    """Construct ordinary Z3 expressions without generic coercion for known sorts."""

    def __init__(self):
        self.integer = z3.IntSort()
        self.cells = None
        self.integers = {}
        self.numbers = {}
        self.built = {}

    def __getattr__(self, name):
        value = getattr(z3, name)
        setattr(self, name, value)
        return value

    def IntVal(self, value, ctx=None):
        if type(value) not in (str, int) or ctx is not None and ctx is not self.integer.ctx:
            return z3.IntVal(value, ctx)
        if value in self.numbers:
            return z3.IntNumRef(self.numbers[value].ast, self.integer.ctx)
        term = z3.IntVal(value, self.integer.ctx)
        if len(self.numbers) < LIMIT:
            self.numbers[value] = term
        return term

    def is_int(self, value):
        if type(value) is z3.IntNumRef:
            return True
        if not isinstance(value, z3.ArithRef) or value.ctx is not self.integer.ctx:
            return z3.is_int(value)
        key = value.ast.value
        if key in self.integers:
            return True
        if z3.Z3_get_sort(value.ctx.ref(), value.ast).value != self.integer.ast.value:
            return False
        if len(self.integers) < LIMIT:
            self.integers[key] = value
        return True

    @repeated
    def read_cell(self, data, index):
        if not isinstance(data, z3.ArrayRef) or data.ctx is not self.integer.ctx or not self.is_int(index):
            return data[index]
        if data.ctx is not index.ctx:
            raise z3.Z3Exception("context mismatch")
        if self.cells is None:
            self.cells = z3.ArraySort(self.integer, self.integer)
        ctx = data.ctx.ref()
        if z3.Z3_get_sort(ctx, data.ast).value != self.cells.ast.value:
            return data[index]
        return z3.ArithRef(z3.Z3_mk_select(ctx, data.ast, index.ast), data.ctx)

    @repeated
    def comparison(self, test, x, y):
        # Let Python order reflected comparisons, including a Z3 numeral
        # on the right of an arithmetic expression.
        return test(x, y)

    @repeated
    def arithmetic(self, op, x, y):
        # Both operands have already passed the verifier's integer check.
        if x.ctx is not y.ctx:
            raise z3.Z3Exception("context mismatch")
        return z3.ArithRef(ARITHMETIC[op](x.ctx.ref(), 2, PAIR(x.ast, y.ast)), x.ctx)

    And = repeated(connective(z3.Z3_mk_and, z3.And))
    Or = repeated(connective(z3.Z3_mk_or, z3.Or))

    @repeated
    def Not(self, term, ctx=None):
        if ctx is None and type(term) is z3.BoolRef:
            return z3.BoolRef(z3.Z3_mk_not(term.ctx.ref(), term.ast), term.ctx)
        return z3.Not(term, ctx)

    @repeated
    def Implies(self, a, b, ctx=None):
        if ctx is None and type(a) is z3.BoolRef and type(b) is z3.BoolRef and a.ctx is b.ctx:
            return z3.BoolRef(z3.Z3_mk_implies(a.ctx.ref(), a.ast, b.ast), a.ctx)
        return z3.Implies(a, b, ctx)

    @repeated
    def If(self, test, yes, no, ctx=None):
        if ctx is None and type(test) is z3.BoolRef:
            if type(yes) is z3.BoolRef and type(no) is z3.BoolRef and test.ctx is yes.ctx is no.ctx:
                return z3.BoolRef(z3.Z3_mk_ite(test.ctx.ref(), test.ast, yes.ast, no.ast), test.ctx)
            if self.is_int(yes) and self.is_int(no) and test.ctx is yes.ctx is no.ctx:
                return z3.ArithRef(z3.Z3_mk_ite(test.ctx.ref(), test.ast, yes.ast, no.ast), test.ctx)
        return z3.If(test, yes, no, ctx)
