"""Suggest instances and witnesses. The checker never imports this search."""

from copy import copy

import z3

from . import integer_kernel as kernel, integer_search, range_kernel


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
}


def terms(ground, prior=()):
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
        elif op == "read":
            data = z3.Array("data:"+args[0], z3.IntSort(ctx), z3.IntSort(ctx))
            value = data[result[args[1]]]
        elif op in ("and", "or") and not args:
            value = z3.BoolVal(op == "and", ctx)
        else:
            value = OPS[op](*(result[i] for i in args))
        result.append(value)
    return result


def trial(ground, action):
    ground.budget.use(len(ground.nodes)+len(ground.memo))
    probe = copy(ground)
    for field in ("nodes", "ids", "memo", "integers", "claims", "fresh", "actions", "rules", "seen"):
        setattr(probe, field, getattr(ground, field).copy())
    probe.instance(action)
    return probe


def candidates(ground):
    # A counterexample or an actual read usually identifies the desired
    # index. Try those before other arithmetic expressions in the program.
    yield from ground.fresh.values()
    for op, *args in ground.nodes:
        if op == "read":
            yield args[1]
    yield from sorted(ground.integers)


def constants(ground):
    # A useful witness can be a number occurring only inside a quantifier
    # or at the boundary of an input interval. Try both adjacent positions.
    starts = {n[1] for n in ground.source if n[0] == "int"}
    for (sort, _), value in (ground.fixed or {}).items():
        if sort == "Int":
            starts.add(value)
        if sort == "Array":
            starts.update(i for i, _ in value[1])
    for n in sorted({v+d for v in starts for d in (-1,0,1)}, key=lambda x: (abs(x), x)):
        if ("int", n) not in ground.ids and n.bit_length() <= kernel.MAX_BITS:
            yield n


def useful(ground, expressions, model, action):
    probe = trial(ground, action)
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
    active = []
    for q in ground.claims:
        truth = model.eval(expressions[q])
        if z3.is_false(truth) and q not in ground.fresh:
            return [q]
        if z3.is_true(truth):
            active.append(q)
    # Distinct fresh counterexamples often name the same position in
    # this particular model. Instantiating a nested claim again there can
    # create another identical counterexample indefinitely. Try new values
    # first. Always reconsider symbolic equality when the model changes.
    evaluated = {}

    def position(step):
        if len(step) == 3:
            return step[0], step[2]
        q, i = step
        if i not in evaluated:
            evaluated[i] = model.eval(expressions[i], model_completion=True).as_long()
        return q, evaluated[i]

    def options():
        choices = list(dict.fromkeys(candidates(ground)))
        for q in reversed(active):
            for i in choices:
                if (q, i) not in ground.seen:
                    yield [q, i]
        for n in constants(ground):
            for q in reversed(active):
                yield [q, "int", n]

    used = {position(step) for step in ground.actions if len(step) > 1}
    for revisit in (False, True) if used else (False,):
        for action in options():
            ground.budget.use()
            if used and (position(action) in used) != revisit:
                continue
            if useful(ground, expressions, model, action):
                return action
    raise kernel.Unsupported("no further range instance found")


def evidence(nodes, variables, model, count):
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
    result = {"instances": ground.actions, "steps": integer_search.refutation(ground.problem(), budget)}
    if fixed is not None:
        result["values"] = fixed
    return result
