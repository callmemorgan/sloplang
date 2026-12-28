"""Suggest instances and witnesses. The checker never imports this search."""

import z3

from .contracts import truncating_division
from . import integer_kernel as kernel, integer_search, range_instances, range_kernel


def array_values(array, value, model):
    """Approximate a solver array by a finite list of constant intervals.

    Stores and piecewise definitions usually change at a literal or its
    successor. Sampling only suggests breakpoints. The checker proves the
    resulting *total* assignment, independently of the solver's model.
    """
    if z3.is_const_array(value) and z3.is_int_value(value.arg(0)):
        return [value.arg(0).as_long(), []]
    points = {0}
    todo, seen = [value], set()
    while todo:
        term = todo.pop()
        if term.get_id() in seen:
            continue
        seen.add(term.get_id())
        if len(seen) > kernel.MAX_NODES:
            raise kernel.Unsupported("array model is too large")
        if z3.is_int_value(term):
            n = term.as_long()
            points.update((n, n+1))
        else:
            todo.extend(term.children())

    def sample(i):
        cell = model.eval(array[i], model_completion=True)
        if not z3.is_int_value(cell):
            raise kernel.Unsupported("expected a concrete array cell")
        return cell.as_long()

    default = last = sample(min(points)-1)
    changes = []
    for i in sorted(points):
        cell = sample(i)
        if cell != last:
            changes.append([i, cell])
            last = cell
    return [default, changes]


def values(nodes, variables, model):
    """Suggest a total assignment for all inputs and symbolic outputs."""
    result = []
    for key in range_kernel.inputs(nodes):
        value = model.eval(variables[key], model_completion=True)
        if key[0] == "Bool":
            result.append(z3.is_true(value))
        elif key[0] == "Int":
            result.append(value.as_long())
        else:
            result.append(array_values(variables[key], value, model))
    return result


OPS = {
    "and": z3.And, "or": z3.Or, "not": z3.Not, "=>": z3.Implies, "if": z3.If,
    "=": lambda x,y: x==y, "!=": lambda x,y: x!=y, "neg": lambda x: -x,
    "<": lambda x,y: x<y, "<=": lambda x,y: x<=y, ">": lambda x,y: x>y, ">=": lambda x,y: x>=y,
    "+": lambda x,y: x+y, "-": lambda x,y: x-y, "*": lambda x,y: x*y,
    "mod": lambda x,y: x%y, "div": lambda x,y: x/y,
    "quot": lambda x,y: truncating_division(z3, x, y)[0],
}


def terms(ground, prior=(), *, cells=False):
    """Give the untrusted search a solver view of the current ground formulas."""
    # A fresh context keeps earlier queries and allocation order from
    # changing the search. Every ground question starts with integer zero.
    result = list(prior)
    ctx = prior[0].ctx if prior else z3.Context()
    for op, *args in ground.nodes[len(result):]:
        if op == "int":
            value = z3.IntVal(args[0], ctx)
        elif op == "bool":
            value = z3.BoolVal(args[0], ctx)
        elif op in ("Int", "Bool"):
            value = (z3.Int if op == "Int" else z3.Bool)(f"term{len(result)}", ctx)
        elif op == "read" and cells:
            value = z3.Int(f"cell{len(result)}", ctx)
        elif op == "read":
            data = z3.Array("data:"+args[0], z3.IntSort(ctx), z3.IntSort(ctx))
            value = data[result[args[1]]]
        elif op in ("and", "or") and not args:
            value = z3.BoolVal(op == "and", ctx)
        else:
            value = OPS[op](*(result[i] for i in args))
        result.append(value)
    return result


def useful(ground, expressions, model, probe):
    extended = terms(probe, expressions)
    rule = extended[probe.rules[-1]]
    if z3.is_false(model.eval(rule, model_completion=True)):
        return True
    # An inner universal may occur under negation. The solver defaults
    # new Booleans to false. Also try true so that a potential failure
    # becomes visible even before we have introduced the inner claim.
    introduced = probe.claims.keys() - ground.claims.keys()
    if introduced:
        truth = z3.BoolVal(True, model.ctx)
        alternate = z3.substitute(rule, *((extended[q], truth) for q in sorted(introduced)))
        return z3.is_false(model.eval(alternate, model_completion=True))
    return False


def next_instance(ground, expressions, model):
    def value(i):
        if i in ground.integers:
            return model.eval(expressions[i], model_completion=True).as_long()
        truth = model.eval(expressions[i])
        return True if z3.is_true(truth) else False if z3.is_false(truth) else None

    test = range_instances.trials(ground, lambda probe: useful(ground, expressions, model, probe))
    action = range_instances.choose(ground, value, test)
    if action is None:
        raise kernel.Unsupported("no further range instance found")
    return action


def bounds(problem, ctx):
    terms = [1, *(z3.Int(f"x{i}", ctx) for i in range(problem.variables))]
    return {i: sum(n*terms[j] for j,n in row.items()) <= 0 for i,row in problem.bounds.items()}


def relevant(problem, count):
    """Ask for a small contradictory subset of the reconstructed clauses.

    The solver only supplies indices. The integer kernel must derive the
    contradiction from those exact clauses, without a solver on replay.
    """
    ctx = z3.Context()
    solver = z3.SolverFor("QF_LIA", ctx=ctx)
    solver.set(rlimit=500_000, random_seed=0)
    atoms = {i: z3.Bool(f"b{i}", ctx) for i in range(1, problem.atoms+1)}
    atoms.update(bounds(problem, ctx))
    clauses = [z3.Or(*(atoms[i] if i>0 else z3.Not(atoms[-i]) for i in clause))
               for clause in problem.clauses]
    count()
    if solver.check(*clauses) != z3.unsat:
        raise kernel.Unsupported("could not isolate a contradiction")
    keep = {term.get_id() for term in solver.unsat_core()}
    return [i for i, clause in enumerate(clauses) if i == 0 or clause.get_id() in keep]


def conflicts(problem, budget, count):
    """Share short arithmetic contradictions between Boolean cases."""
    ctx = z3.Context()
    boolean = z3.SolverFor("QF_FD", ctx=ctx)
    theory = z3.SolverFor("QF_LIA", ctx=ctx)
    for solver in (boolean, theory):
        solver.set(rlimit=200_000, random_seed=0)
    atoms = {i: z3.Bool(f"b{i}", ctx) for i in range(1, problem.atoms+1)}
    atoms.update({-i: z3.Not(t) for i,t in atoms.items()})
    edges = bounds(problem, ctx)
    edges.update({-i: z3.Not(t) for i,t in edges.items()})
    lookup = {term.get_id(): i for i,term in edges.items()}
    used = sorted({abs(i) for clause in problem.clauses for i in clause if abs(i) in problem.bounds})
    boolean.add(*(z3.Or(*(atoms[i] for i in clause)) for clause in problem.clauses))
    result = []
    for _ in range(512):
        count()
        status = boolean.check()
        if status == z3.unsat:
            return result
        if status != z3.sat:
            raise kernel.Unsupported("could not split the Boolean cases")
        model = boolean.model()
        literals = [i if z3.is_true(model.eval(atoms[i])) else -i for i in used]
        count()
        if theory.check(*(edges[i] for i in literals)) != z3.unsat:
            raise kernel.Unsupported("could not isolate an arithmetic conflict")
        core = sorted(lookup[t.get_id()] for t in theory.unsat_core())
        rows = [problem.bounds[i] if i > 0 else kernel.opposite(problem.bounds[-i]) for i in core]
        steps = integer_search.derive(rows, budget)
        if steps is None:
            steps = integer_search.split_range(rows, budget, 0)
        problem.conflict([core, steps], budget)
        boolean.add(z3.Or(*(atoms[-i] for i in core)))
        result.append([core, steps])
    raise kernel.Unsupported("too many arithmetic conflicts")


def boolean_refutation(problem, budget, fixed=None, depth=0):
    """After theory conflicts, only the Boolean case split remains.

    Frequent literals in short clauses make good splits, especially
    when both signs occur. The checker still visits both children.
    """
    if depth > kernel.MAX_DEPTH:
        raise kernel.Unsupported("case split depth exceeded")
    state = problem.propagate(set() if fixed is None else fixed, budget)
    if state is None:
        return []
    fixed, _, pending = state
    atom = integer_search.choose_atom(pending)
    return [atom, boolean_refutation(problem, budget, fixed | {atom}, depth+1),
            boolean_refutation(problem, budget, fixed | {-atom}, depth+1)]


def read_pairs(ground, count):
    """Refine independent integer cells only where a model disagrees.

    If the weaker question is already impossible, every actual array
    satisfies the chosen equalities too. No candidate model from this
    search ever supplies a witness.
    """
    reads = [(i, *node[1:]) for i, node in enumerate(ground.nodes) if node[0] == "read"]
    if len(reads) < 20:
        return None
    expr = terms(ground, cells=True)
    solver = z3.SolverFor("QF_AUFLIA", ctx=expr[0].ctx)
    solver.set(rlimit=500_000, random_seed=0)
    solver.add(expr[ground.root], *(expr[i] for i in ground.rules))
    pairs = {}
    for _ in range(128):
        count()
        status = solver.check(*pairs.values())
        if status == z3.unsat:
            keep = {term.get_id() for term in solver.unsat_core()}
            return [list(pair) for pair in sorted(pairs) if pairs[pair].get_id() in keep]
        if status != z3.sat:
            break
        model = solver.model()
        seen = {}
        before = len(pairs)
        for i, name, at in reads:
            index = model.eval(expr[at], model_completion=True).as_long()
            value = model.eval(expr[i], model_completion=True).as_long()
            j, prev, other = seen.setdefault((name, index), (i, at, value))
            if value != other and (j, i) not in pairs:
                pairs[j, i] = z3.Implies(expr[at] == expr[prev], expr[i] == expr[j])
        if len(pairs) == before or len(pairs)*3 >= kernel.MAX_NODES:
            break
    # Fall back to all read pairs. Unsuccessful search is never evidence.
    return None


def count_evidence(nodes, variables, model, budget):
    """Try a solver model, then search with the actual prefix semantics."""
    from . import local_ranges

    candidate = None
    if model is not None:
        try:
            candidate = values(nodes, variables, model)
        except kernel.Invalid:
            pass
    return local_ranges.count_evidence(nodes, budget, suggested=candidate)


def evidence(nodes, variables, model, count, count_clause=None):
    budget = kernel.Budget()
    fixed = None if model is None else values(nodes, variables, model)
    ground = range_kernel.Ground(nodes, budget, values=fixed)
    if ground.claims:
        expressions = terms(ground)
        solver = z3.SolverFor("QF_AUFLIA", ctx=expressions[0].ctx)
        solver.set(rlimit=200_000, random_seed=0)
        solver.add(expressions[ground.root])
        while True:
            count()
            state = solver.check()
            if state == z3.unsat:
                break
            if state != z3.sat:
                raise kernel.Unsupported("could not select range instances")
            action = next_instance(ground, expressions, solver.model())
            rule = ground.instance(action)
            expressions = terms(ground, expressions)
            solver.add(expressions[rule])
    # The solver can settle 0/d even with d < 0. The integer rules for
    # logical division need d > 0, which can follow from the cell type
    # and a nonzero guard. Include those actual range instances as well.
    if fixed is None and any(n[0] in ("div", "mod", "quot") and ground.nodes[n[2]][0] != "int"
                             for n in ground.nodes):
        from . import local_ranges
        local_ranges.product_bounds(ground)
    result = {"instances": ground.actions}
    pairs = read_pairs(ground, count) if fixed is None else None
    if pairs is not None:
        result["pairs"] = pairs
    if any(n[0] == "lambda" for n in nodes):
        # Output at one index usually needs only a few of the writes.
        # Delay the rest and keep a resolution trace for the checker.
        problem = integer_search.SearchProblem(ground.lower(pairs), budget)
        proof, _ = integer_search.solve_cases(problem, budget)
        if proof is None:
            raise kernel.Unsupported("could not refute the selected output cases")
        if fixed is not None:
            result["values"] = fixed
        return {**result, **proof}
    problem = ground.problem(pairs)
    if problem.products and not ground.claims and not ground.prefixes and not any(n[0] == "read" for n in ground.nodes):
        result["steps"] = integer_search.refutation(problem, budget)
        if fixed is not None:
            result["values"] = fixed
        return result
    # Most formulas need only a few arithmetic steps. Reserve enough
    # work for a second attempt without unrelated branches and aliases.
    limit = min(200_000, max(0, budget.remaining // 2))
    first = kernel.Budget(limit)
    try:
        result["steps"] = integer_search.refutation(problem, first)
    except kernel.Unsupported:
        budget.use(limit)
        count_clause = count_clause or count
        result["clauses"] = relevant(problem, count_clause)
        smaller = problem.subset(result["clauses"])
        limit = min(300_000, max(0, budget.remaining // 2))
        try:
            result["steps"] = integer_search.refutation(smaller, kernel.Budget(limit))
        except kernel.Unsupported:
            budget.use(limit)
            result["conflicts"] = conflicts(smaller, budget, count_clause)
            limit = min(200_000, max(0, budget.remaining // 4))
            try:
                result["steps"] = boolean_refutation(smaller, kernel.Budget(limit))
            except kernel.Unsupported:
                budget.use(limit)
                result["steps"] = integer_search.resolution(smaller, budget)
    if fixed is not None:
        result["values"] = fixed
    return result
