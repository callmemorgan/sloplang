"""Check finite instances of quantified claims using the integer kernel.

Each ground occurrence of a universal claim gets a Boolean q. A real
model can extend to these Booleans and to every fresh counterexample.
Consequently a refutation of the weaker ground question rules out a real
model. A solution of that weaker question would prove nothing.
"""

from . import count_kernel, division_kernel, integer_kernel as kernel, slice_terms


MAX_INSTANCES = 512
MAX_CELLS = 256
MAX_BINDERS = 16
MAX_COUNT_SPAN = 8
LEAVES = {"Int", "Bool", "int", "bool"}


def inputs(nodes):
    """Free variables in the original question, including whole input arrays."""
    names = {}
    for op, *args in nodes:
        if op in ("Int", "Bool", "read", "array"):
            key = "Array" if op in ("read", "array") else op
            names[key, args[0]] = None
    return names


def fixed_values(nodes, values):
    names = inputs(nodes)
    if type(values) is not list or len(values) != len(names):
        raise kernel.Invalid("expected a value for every free variable")
    for key, value in zip(names, values, strict=True):
        if key[0] == "Int":
            kernel.number(value)
        elif key[0] == "Bool":
            if type(value) is not bool:
                raise kernel.Invalid("expected a Boolean witness")
        else:
            if (type(value) is not list or len(value) != 2 or type(value[1]) is not list or
                    len(value[1]) > MAX_CELLS):
                raise kernel.Invalid("expected a bounded list of array entries and a default")
            default, cells = value
            kernel.number(default)
            last = None
            for pair in cells:
                if type(pair) is not list or len(pair) != 2:
                    raise kernel.Invalid("invalid array witness entry")
                i, v = map(kernel.number, pair)
                if last is not None and i <= last:
                    raise kernel.Invalid("array witness indices must increase")
                last = i
        names[key] = value
    return names


class Ground:
    """Reconstruct a ground question. No formula is read from the proof.

    well_formed already rules out an unbound index, an array in place of a
    scalar and a name that is a number. The checks for them are a second guard.
    """

    def __init__(self, nodes, budget, *, values=None, count_span=0):
        self.source = nodes = kernel.well_formed(nodes)
        self.budget = budget
        self.fixed = fixed_values(nodes, values) if values is not None else None
        self.nodes = []
        self.ids = {}
        self.memo = {}
        self.integers = set()
        self.claims = {}
        self.fresh = {}
        self.prefixes = {}
        self.count_span = count_span
        self.actions = []
        self.rules = []
        self.seen = set()
        self.put("int", 0)
        root = self.visit(len(nodes)-1, ())
        # A witness needs proof that the *negation* is impossible for the
        # supplied complete assignment. Sampling a few cells is insufficient.
        self.root = self.put("not", root) if self.fixed is not None else root

    def put(self, op, *args):
        self.budget.use(1+len(args))
        key = op, *args
        if key not in self.ids:
            if len(self.nodes) >= kernel.MAX_NODES:
                raise kernel.Unsupported("ground question exceeds the node limit")
            pos = len(self.nodes)
            self.ids[key] = pos
            self.nodes.append(key)
            if op in ("Int", "int", "+", "-", "neg", "*", "div", "mod", "quot", "read") or (
                    op == "if" and args[1] in self.integers):
                self.integers.add(pos)
        return self.ids[key]

    def read(self, array, index):
        if self.fixed is None:
            return self.put("read", array, index)
        default, cells = self.fixed["Array", array]
        result = self.put("int", default)
        for i, value in cells:
            # Each sorted breakpoint gives the value from i up to the
            # next breakpoint. This fixes a value at every integer index.
            match = self.put(">=", index, self.put("int", i))
            result = self.put("if", match, self.put("int", value), result)
        return result

    def select(self, source, index, scope):
        """Push a read through a constant array, updates and branch choices."""
        key = source, scope, index
        if key not in self.memo:
            self.budget.use()
            op, *args = self.source[source]
            if op == "array":
                pos = self.read(args[0], index)
            elif op == "lambda":
                # Reading a computed array substitutes the actual index
                # for its innermost binder. Outer quantifiers stay in scope.
                if len(scope) >= MAX_BINDERS:
                    raise kernel.Unsupported("array nesting exceeds the binder limit")
                pos = self.visit(args[0], (index, *scope))
            elif op == "fill":
                pos = self.visit(args[0], scope)
            elif op == "store":
                before, at, value = args
                match = self.put("=", index, self.visit(at, scope))
                pos = self.put("if", match, self.visit(value, scope), self.select(before, index, scope))
            elif op == "array_if":
                test, yes, no = args
                pos = self.put("if", self.visit(test, scope), self.select(yes, index, scope),
                               self.select(no, index, scope))
            else:
                raise kernel.Invalid("expected a readable integer array")
            self.memo[key] = pos
        return self.memo[key]

    def visit(self, source, scope):
        key = source, scope
        if key not in self.memo:
            self.budget.use()
            op, *args = self.source[source]
            if op == "bound":
                depth, = args
                if not 0 <= depth < len(scope):
                    raise kernel.Invalid("unbound index in a range question")
                pos = scope[depth]
            elif op == "forall":
                if len(scope) >= MAX_BINDERS:
                    raise kernel.Unsupported("range nesting exceeds the binder limit")
                # Program variables have string names. Internal numbers
                # identify fresh symbols and cannot capture a program name.
                pos = self.put("Bool", len(self.claims))
                self.claims[pos] = (args[0], scope)
            elif op == "read":
                pos = self.read(args[0], self.visit(args[1], scope))
            elif op == "select":
                pos = self.select(args[0], self.visit(args[1], scope), scope)
            elif op == "prefix":
                pos = count_kernel.prefix(self, args[0], self.visit(args[1], scope), self.visit(args[2], scope), scope)
            elif op in ("array", "store", "array_if", "fill", "lambda"):
                raise kernel.Invalid("array used as a scalar")
            elif op in ("Int", "Bool") and type(args[0]) is not str:
                raise kernel.Invalid("expected a named source variable")
            elif op in ("Int", "Bool") and self.fixed is not None:
                pos = self.put(op.lower(), self.fixed[op, args[0]])
            elif op in LEAVES:
                pos = self.put(op, *args)
            else:
                pos = self.put(op, *(self.visit(child, scope) for child in args))
            self.memo[key] = pos
        return self.memo[key]

    def instance(self, action):
        if len(self.actions) >= MAX_INSTANCES:
            raise kernel.Unsupported("too many range instances")
        if (type(action) is not list or len(action) not in (1, 2, 3)
                or type(action[0]) is not int or action[0] not in self.claims
                or len(action) == 2 and type(action[1]) is not int
                or len(action) == 3 and (action[1] != "int" or type(action[2]) is not int)):
            raise kernel.Invalid("invalid range instance")
        if tuple(action) in self.seen:
            raise kernel.Invalid("repeated range instance")
        q = action[0]
        body, scope = self.claims[q]
        if len(action) == 1:
            # If q is false, choose a fresh k where the predicate is false.
            # Never let the file pick k, or reuse k for a different scope.
            # Its name is the claim, so no two claims can share one.
            index = self.put("Int", q)
            self.fresh[q] = index
            claim = self.visit(body, (index, *scope))
            rule = self.put("=>", claim, q)
        else:
            # If q is true we can instantiate it with any literal or an
            # existing integer term. The body still comes from the source.
            index = self.put("int", kernel.number(action[2])) if len(action) == 3 else action[1]
            if index not in self.integers:
                raise kernel.Invalid("a range instance needs an existing integer")
            claim = self.visit(body, (index, *scope))
            rule = self.put("=>", q, claim)
        self.seen.add(tuple(action))
        self.actions.append(action)
        self.rules.append(rule)
        return rule

    def lower(self, pairs=None):
        question = kernel.Question((*self.nodes, ("and", self.root, *self.rules)))
        self.budget.use(len(question))
        lowered = slice_terms.lower(question, refutation_pairs=pairs)
        self.budget.use(len(lowered))
        return lowered

    def problem(self, pairs=None):
        return division_kernel.Problem(self.lower(pairs), self.budget)


def check(nodes, evidence, budget, *, witness):
    required = {"instances", "steps"} | ({"values"} if witness else set())
    if type(evidence) is dict and "count_span" in evidence:
        span = evidence["count_span"]
        if (witness or type(span) is not int or not 1 <= span <= MAX_COUNT_SPAN
                or not any(n[0] == "prefix" for n in nodes)):
            raise kernel.Invalid("invalid byte count span")
        required.add("count_span")
    if type(evidence) is dict and "pairs" in evidence:
        if witness or type(evidence["pairs"]) is not list:
            raise kernel.Invalid("read pairs are only for refutations")
        required.add("pairs")
    if (type(evidence) is not dict or set(evidence) not in (
            required, required | {"clauses"}, required | {"clauses", "conflicts"})
            or type(evidence["instances"]) is not list):
        raise kernel.Invalid("expected range instances and a checked refutation")
    if witness and type(evidence["values"]) is not list:
        raise kernel.Invalid("missing range witness values")
    ground = Ground(nodes, budget, values=evidence.get("values"), count_span=evidence.get("count_span", 0))
    for action in evidence["instances"]:
        ground.instance(action)
    problem = ground.problem(evidence.get("pairs"))
    if "clauses" in evidence:
        # Removing constraints can only make a refutation harder. A
        # surviving contradiction therefore applies to the whole question.
        problem = problem.subset(evidence["clauses"])
        budget.use(len(problem.clauses))
    conflicts = evidence.get("conflicts", [])
    if type(conflicts) is not list or len(conflicts) > kernel.MAX_ROWS:
        raise kernel.Invalid("expected a bounded list of arithmetic conflicts")
    for item in conflicts:
        problem.conflict(item, budget)
    problem.refute(evidence["steps"], budget)
