"""Check evidence for quantifier-free integer and Boolean questions.

This module has no solver dependency. A witness is a value for each
variable. A refutation can derive the empty clause by resolution or
cover both sides of every split with a Boolean conflict or impossible
integer inequality. All constraints come from the question, never from
the supplied evidence.
"""

from copy import copy
from math import gcd


MAX_BITS = 2048
MAX_NODES = 4096
MAX_ROWS = 8192
MAX_DEPTH = 128
MAX_WORK = 2_000_000
NEEDS_LOWERING = {"read", "bound", "forall", "select", "array", "fill", "store", "array_if", "lambda", "prefix"}
# The sort of a node from its operator and the sorts of its children. B is
# Bool, I is Int and A is an array of integers.
SORTS = {f"{op} {sorts}": sort for sort, row in (
    ("B", "not B, => BB, = II, = BB, != II, != BB, <= II, < II, >= II, > II, if BBB, forall B"),
    ("I", "neg I, + II, - II, * II, div II, mod II, quot II, if BII, read I, select AI, prefix AII"),
    ("A", "fill I, store AII, array_if BAA, lambda I")) for op, sorts in map(str.split, row.split(", "))}
LEAVES = {"int": ("I", int), "Int": ("I", str), "bound": ("I", int), "bool": ("B", bool), "Bool": ("B", str),
          "array": ("A", str)}


class Invalid(ValueError):
    """An invalid certificate, or a question beyond this kernel's limits."""


class Unsupported(Invalid):
    """This question needs more than the supported linear integer rules."""


class Budget:
    def __init__(self, remaining=MAX_WORK):
        self.remaining = remaining

    def use(self, n=1):
        self.remaining -= n
        if self.remaining < 0:
            raise Unsupported("integer proof exceeds the work limit")


def number(n):
    if type(n) is not int or n.bit_length() > MAX_BITS:
        raise Invalid("expected a bounded integer")
    return n


class Question(tuple):
    """Nodes that passed well_formed, or that the kernel derived from such nodes."""


def well_formed(nodes):
    """Require a closed, typed formula whose children come first.

    The rules rely on it and most never look again. Each Int and Bool node
    gets a value of its own, so two nodes for one name would let a witness
    claim that a < a.
    """
    if not 0 < len(nodes) <= MAX_NODES:
        raise Unsupported("integer question exceeds the node limit")
    if type(nodes) is Question:
        return nodes
    sorts, names = [], set()
    unbound = {}  # How many binders a node still needs around it.
    for at, (op, *args) in enumerate(nodes):
        if op in LEAVES:
            sort, kind = LEAVES[op]
            if len(args) != 1 or type(args[0]) is not kind:
                raise Invalid("malformed literal or name in a question")
            if op == "bound":
                if args[0] < 0:
                    raise Invalid("expected a binder")
                unbound[at] = args[0]+1
            elif op in ("Int", "Bool"):
                if (op, args[0]) in names:
                    raise Invalid("two nodes for one unknown")
                names.add((op, args[0]))
            sorts.append(sort)
            continue
        if op == "read" and (not args or type(args.pop(0)) is not str):
            raise Invalid("expected a named array")
        key, depth = f"{op} ", 0
        for i in args:
            if type(i) is not int or not 0 <= i < at:
                raise Invalid("a child must come before its parent")
            key += sorts[i]
            if i in unbound:
                depth = max(depth, unbound[i])
        if key in SORTS:
            sorts.append(SORTS[key])
        elif op in ("and", "or") and key.count("B") == len(args):
            sorts.append("B")
        else:
            raise Invalid("unknown operator or wrong sorts in a question")
        if op in ("forall", "lambda"):
            depth -= 1
        if depth > 0:
            unbound[at] = depth
    if sorts[-1] != "B" or at in unbound:
        raise Invalid("expected a closed Boolean question")
    return Question(nodes)


# Sparse linear forms. Key 0 is the constant, all other keys are
# variables. An inequality represents form <= 0.
def linear(a, b, k=1, m=1):
    out = {}
    for factor, form in ((k, a), (m, b)):
        for key, coefficient in form.items():
            value = number(out.get(key, 0) + factor*coefficient)
            if value:
                out[key] = value
            else:
                out.pop(key, None)
    return out


def normalize(form):
    # If 3*x + 3*y <= 5, then x + y <= floor(5/3). The same
    # rounding rule applies to a negative bound.
    divisor = gcd(*(n for key, n in form.items() if key))
    if divisor < 2:
        return form
    out = {key: n//divisor for key, n in form.items() if key}
    offset = -((-form.get(0, 0))//divisor)
    if offset:
        out[0] = offset
    return out


def opposite(form):
    # not (x <= 0) iff 1 - x <= 0 over the integers.
    return linear({0: 1}, form, 1, -1)


def eliminate(left, right, variable):
    """Take a positive combination eliminating exactly the requested variable."""
    a, b = left.get(variable, 0), right.get(variable, 0)
    if variable <= 0 or a*b >= 0:
        raise Invalid("elimination requires opposite, nonzero coefficients")
    divisor = gcd(a, b)
    return normalize(linear(left, right, abs(b)//divisor, abs(a)//divisor))


def impossible(form):
    return len(form) == 1 and form.get(0, 0) > 0


def trunc_div(n, d):
    """Exact signed quotient for a nonzero divisor, rounded toward zero."""
    magnitude = abs(n) // abs(d)
    return magnitude if (n < 0) == (d < 0) else -magnitude


def operation_value(op, items):
    """Propagate an undefined division until its value is immaterial."""
    if op == "if":
        test, yes, no = items
        if test is not None:
            return yes if test else no
    elif op in ("and", "or"):
        decisive = op == "or"
        if any(v is decisive for v in items):
            return decisive
        return None if None in items else not decisive
    elif op == "=>":
        if items[0] is False or items[1] is True:
            return True
        return None if None in items else False
    if None in items:
        return None
    if op == "not":
        return not items[0]
    if op == "neg":
        return -items[0]
    a, b = items
    if op == "=":
        return a == b
    if op == "!=":
        return a != b
    if op == "<=":
        return a <= b
    if op == "<":
        return a < b
    if op == ">=":
        return a >= b
    if op == ">":
        return a > b
    if op == "+":
        return number(a+b)
    if op == "-":
        return number(a-b)
    if op == "*":
        return number(a*b)
    if op == "quot":
        return trunc_div(a, b) if b else None
    if op == "div":
        return a//b if b > 0 else None
    if op == "mod":
        return a % b if b > 0 else None
    raise Unsupported("unknown operation")


def values_of(nodes, witness):
    """Evaluate the original expression, including every Boolean connective."""
    if type(witness) is not list:
        raise Invalid("expected a witness list")
    values = []
    used = 0
    for op, *args in nodes:
        if op in ("int", "bool"):
            value, = args
        elif op in ("Int", "Bool"):
            if used >= len(witness):
                raise Invalid("missing witness value")
            value = witness[used]
            used += 1
            if type(value) is not (int if op == "Int" else bool):
                raise Invalid("wrong witness type")
        elif op in NEEDS_LOWERING:
            raise Unsupported("slice and range questions need the corresponding proof rules")
        else:
            value = operation_value(op, [values[i] for i in args])
        values.append(value if value is None or type(value) is bool else number(value))
    if used != len(witness):
        raise Invalid("wrong number of witness values")
    return values


def value_of(nodes, witness):
    value = values_of(nodes, witness)[-1]
    if value is None:
        raise Unsupported("division is undefined in this assignment")
    return value


def matches(nodes, witness):
    return values_of(well_formed(nodes), witness)[-1] is True


def evaluate(nodes, witness):
    if not matches(nodes, witness):
        raise Invalid("witness does not satisfy the question")


class Problem:
    """Translate a typed expression DAG to clauses and integer bounds.

    Positive and negative Boolean literals are opposite signs of the same
    atom. Atom 1 is true. Integer terms use a separate variable space.
    """
    def __init__(self, nodes):
        nodes = well_formed(nodes)
        self.atoms = 1
        self.variables = 0
        self.clauses = []
        self.bounds = {}
        self.quotients = {}
        self.predicates = {}
        self.symbols = {}
        self.clauses.append((1,))
        terms = []
        for op, *args in nodes:
            if op == "int":
                term = {0: number(args[0])} if args[0] else {}
            elif op == "bool":
                term = 1 if args[0] else -1
            elif op == "Int":
                term = self.integer()
                self.symbols[len(terms)] = self.variables
            elif op == "Bool":
                term = self.atom()
                self.symbols[len(terms)] = term
            elif op in NEEDS_LOWERING:
                raise Unsupported("slice and range questions need the corresponding proof rules")
            else:
                term = self.operation(op, [terms[i] for i in args])
            terms.append(term)
        self.clause(terms[-1])

    def atom(self):
        self.atoms += 1
        return self.atoms

    def integer(self):
        self.variables += 1
        return {self.variables: 1}

    def clause(self, *literals):
        if len(self.clauses) >= MAX_ROWS:
            raise Unsupported("too many Boolean clauses")
        self.clauses.append(tuple(dict.fromkeys(literals)))

    def both(self, args):
        literals = set(args)
        if -1 in literals or any(-i in literals for i in literals):
            return -1
        literals.discard(1)
        if len(literals) <= 1:
            return next(iter(literals), 1)
        result = self.atom()
        ordered = sorted(literals)
        for i in ordered:
            self.clause(-result, i)
        self.clause(result, *(-i for i in ordered))
        return result

    def either(self, *args):
        return -self.both([-i for i in args])

    def le(self, a, b):
        row = normalize(linear(a, b, 1, -1))
        if not row or len(row) == 1 and 0 in row:
            return -1 if impossible(row) else 1
        key = tuple(sorted(row.items()))
        if key not in self.predicates:
            atom = self.atom()
            self.predicates[key] = atom
            self.predicates[tuple(sorted(opposite(row).items()))] = -atom
            self.bounds[atom] = row
        return self.predicates[key]

    def operation(self, op, args):
        if op == "not":
            return -args[0]
        if op == "and":
            return self.both(args)
        if op == "or":
            return self.either(*args)
        if op == "=>":
            return self.either(-args[0], args[1])
        if op == "if":
            test, a, b = args
            if test in (1, -1) or a == b:
                return b if test == -1 else a
            if type(a) is int:
                return self.both([self.either(-test, a), self.either(test, b)])
            result = self.integer()
            for guard, value in ((test, a), (-test, b)):
                self.clause(-guard, self.le(result, value))
                self.clause(-guard, self.le(value, result))
            return result
        if op == "neg":
            return linear({}, args[0], 1, -1)
        a, b = args
        if op in ("=", "!="):
            if type(a) is int:
                equal = self.both([self.either(-a, b), self.either(a, -b)])
            else:
                equal = self.both([self.le(a, b), self.le(b, a)])
            return equal if op == "=" else -equal
        if op == "<=":
            return self.le(a, b)
        if op == ">=":
            return self.le(b, a)
        if op == "<":
            return -self.le(b, a)
        if op == ">":
            return -self.le(a, b)
        if op in ("+", "-"):
            return linear(a, b, 1, 1 if op == "+" else -1)
        if op == "*" and a.keys() <= {0}:
            a, b = b, a
        if not b.keys() <= {0}:
            raise Unsupported("expected a constant factor or divisor")
        n = b.get(0, 0)
        if op == "*":
            return linear(a, {}, n)
        if op not in ("div", "mod") or n <= 0:
            raise Unsupported("expected a positive integer divisor")
        # The unique quotient q satisfies 0 <= a - n*q < n.
        key = (tuple(sorted(a.items())), n)
        if key not in self.quotients:
            q = self.integer()
            r = linear(a, q, 1, -n)
            self.clause(self.le({}, r))
            self.clause(self.le(r, {0: n-1}))
            self.quotients[key] = q, r
        return self.quotients[key][op == "mod"]

    def subset(self, indices):
        """Forget clauses, never add assumptions or change atom meanings."""
        if type(indices) is not list or not 0 < len(indices) <= len(self.clauses) or indices[0] != 0:
            raise Invalid("expected a list of clause indices starting at zero")
        smaller = copy(self)
        smaller.clauses = []
        last = -1
        for i in indices:
            if type(i) is not int or not last < i < len(self.clauses):
                raise Invalid("clause indices must increase within the original question")
            smaller.clauses.append(self.clauses[i])
            last = i
        return smaller

    def conflict(self, item, budget):
        """Prove selected signed inequalities inconsistent before using their negation."""
        if (type(item) is not list or len(item) != 2 or type(item[0]) is not list
                or not 0 < len(item[0]) <= len(self.bounds)):
            raise Invalid("expected signed bounds and a contradiction")
        literals, steps = item
        rows = []
        seen = set()
        for i in literals:
            if type(i) is not int or abs(i) not in self.bounds or abs(i) in seen:
                raise Invalid("invalid or repeated bound in a conflict")
            seen.add(abs(i))
            row = self.bounds[abs(i)]
            budget.use(1+len(row))
            rows.append(row if i > 0 else opposite(row))
        self.refute_rows(rows, steps, budget, 0)
        self.clause(*(-i for i in literals))

    def propagate(self, fixed, budget):
        # A clause with exactly one remaining literal forces that literal.
        fixed = fixed.copy()
        while True:
            changed = False
            pending = []
            for clause in self.clauses:
                budget.use(1+len(clause))
                if any(lit in fixed for lit in clause):
                    continue
                remaining = [lit for lit in clause if -lit not in fixed]
                if not remaining:
                    return None
                if len(remaining) == 1:
                    fixed.add(remaining[0])
                    changed = True
                else:
                    pending.append(remaining)
            if not changed:
                break
        rows = []
        for atom, form in self.bounds.items():
            if atom in fixed:
                rows.append(form)
            elif -atom in fixed:
                rows.append(opposite(form))
        return fixed, rows, pending

    def resolve(self, proof, budget):
        """Derive the empty clause using pairs of earlier clauses."""
        if not proof or len(self.clauses)+len(proof) > MAX_ROWS:
            raise Invalid("empty or oversized resolution proof")
        clauses = self.clauses.copy()
        for step in proof:
            if type(step) is not list or len(step) != 3 or any(type(n) is not int for n in step):
                raise Invalid("expected two clause indices and a signed pivot")
            i, j, pivot = step
            if not (0 <= i < len(clauses) and 0 <= j < len(clauses)) or i == j:
                raise Invalid("invalid resolution parents")
            left, right = clauses[i], clauses[j]
            budget.use(1+len(left)+len(right))
            if not 1 <= abs(pivot) <= self.atoms or pivot not in left or -pivot not in right:
                raise Invalid("resolution requires opposite signs of the same atom")
            # Whatever the pivot's truth value, at least one parent must
            # hold by a different literal. Keep all such alternatives.
            result = (set(left)-{pivot}) | (set(right)-{-pivot})
            if any(-literal in result for literal in result):
                raise Invalid("tautological resolution step")
            clauses.append(tuple(result))
            if not result and len(clauses) != len(self.clauses)+len(proof):
                raise Invalid("extra steps after resolution contradiction")
        if clauses[-1]:
            raise Invalid("resolution did not derive the empty clause")

    def refute(self, steps, budget, fixed=None, depth=0):
        """Check a resolution proof or a complete tree of case splits."""
        if type(steps) is not list or depth > MAX_DEPTH:
            raise Invalid("bad case tree or too deeply nested")
        if depth == 0 and fixed is None and steps and steps[0] == "resolve":
            self.resolve(steps[1:], budget)
            return
        state = self.propagate(set() if fixed is None else fixed, budget)
        if state is None:
            if steps:
                raise Invalid("extra steps after Boolean contradiction")
            return
        fixed, rows, _ = state
        if steps and type(steps[0]) is int:
            atom = steps[0]
            if len(steps) != 3 or not 1 < atom <= self.atoms or atom in fixed or -atom in fixed:
                raise Invalid("invalid case split")
            self.refute(steps[1], budget, fixed | {atom}, depth+1)
            self.refute(steps[2], budget, fixed | {-atom}, depth+1)
            return
        self.refute_rows(rows, steps, budget, depth)

    def refute_rows(self, rows, steps, budget, depth):
        if type(steps) is not list or depth > MAX_DEPTH:
            raise Invalid("bad integer split or too deeply nested")
        if steps and steps[0] == "cut":
            if len(steps) != 5 or not 1 <= number(steps[1]) <= self.variables:
                raise Invalid("invalid integer split")
            # Every integer is <= k or >= k+1, regardless of the search
            # algorithm's estimate of its range. Require both children.
            var, k = steps[1], number(steps[2])
            budget.use(len(rows)+1)
            cut = {var: 1, 0: -k}
            self.refute_rows(rows+[cut], steps[3], budget, depth+1)
            self.refute_rows(rows+[opposite(cut)], steps[4], budget, depth+1)
            return
        for step in steps:
            if type(step) is not list or len(step) != 3 or any(type(i) is not int for i in step):
                raise Invalid("expected two earlier rows and an integer variable")
            i, j, var = step
            if not (0 <= i < len(rows) and 0 <= j < len(rows)) or len(rows) >= MAX_ROWS:
                raise Invalid("invalid row reference or too many inequalities")
            budget.use(1+len(rows[i])+len(rows[j]))
            rows.append(eliminate(rows[i], rows[j], var))
        if not rows or not impossible(rows[-1]):
            raise Invalid("case does not end in a contradiction")
