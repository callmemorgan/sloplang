"""Resolve verified scalar equations without executing a user function."""

if __package__:
    from .induction import preorder, proof_order
else:
    from induction import preorder, proof_order


MAX_EXPANSIONS = 4096


def applications(node):
    # Include logical clauses within bodies. The runtime call graph skips
    # their entire subtree, including applications nested in arguments.
    if node.kind == "proof_call":
        yield node
    for part in node.args:
        yield from applications(part)


def equation(fn):
    """Return a defining equation's other side, independent of out."""
    for clause in fn.post:
        term = clause.args[0]
        if term.kind == "compare" and len(term.args) == 3 and term.args[1].text == "==":
            a, _, b = term.args
            for result, value in ((a, b), (b, a)):
                if (result.kind == "variable" and result.args[0].text == "out" and
                        not any(n.kind == "NAME" and n.text == "out" for n in preorder(value))):
                    return value
    return None


class Equations:
    """Keep executable edges distinct from proof dependencies."""

    def __init__(self, functions):
        self.header = {}
        self.sites = {}
        for symbol, fn in functions.items():
            header = tuple(site for n in fn.node.args[3:-1] for site in applications(n))
            self.header[symbol] = tuple(site.text for site in header)
            self.sites[symbol] = header + tuple(applications(fn.body))
        self.values = {}
        self.checked = set()
        self.order = ()

    def plan(self, program, runtime):
        self.checked.clear()
        self.values.clear()
        order, recursive, layers = proof_order(runtime)
        if not any(self.sites.values()):
            self.order = order
            return order, recursive, layers

        combined = {}
        scalar = set(program.bounds) | {"Bool"}
        for symbol, sites in self.sites.items():
            caller = program.functions[symbol]
            for site in sites:
                target = program.functions.get(site.text)
                if (not target or target.template or target.symbol == "main" or
                        not site.args or site.args[0].kind != "NAME" or site.args[0].text != target.base or
                        not target.public and caller.file != target.file):
                    program.reject(caller, site, "proof_reference", "invalid function reference in a proof")
            combined[symbol] = runtime[symbol] + tuple(site.text for site in sites)
        self.order, groups, _ = proof_order(combined)
        # Recursive executable calls have their own termination rule. An
        # equation can only be used after its defining body has passed.
        for symbol, sites in self.sites.items():
            caller = program.functions[symbol]
            for site in sites:
                target = program.functions[site.text]
                if target.symbol in groups.get(symbol, ()):
                    program.reject(caller, site, "unsupported_proof", "a proof call would be circular",
                                   callee=target.name,
                                   cycle=[program.functions[s].name for s in groups[symbol]])
                if target.symbol not in self.values:
                    if (target.effects or program.output.used[target.symbol] or target.result not in scalar
                            or any(mode != "values" or ty not in scalar for _, ty, mode in target.params)):
                        program.reject(caller, site, "unsupported_proof",
                                       "a proof call needs a pure function with scalar arguments and result",
                                       callee=target.name)
                    definition = equation(target)
                    if definition is None:
                        program.reject(caller, site, "missing_equation",
                                       "a proof call needs an ensures clause defining out by equality",
                                       callee=target.name)
                    self.values[target.symbol] = definition
        # Ghost edges add no stack frames to the executable.
        return self.order, recursive, layers

    def report(self, program, fn):
        rows = []
        for site in self.sites[fn.symbol]:
            target = program.functions[site.text]
            rows.append({"callee": target.name, "callee_file": program.paths[target.file],
                         "file": program.paths[fn.file], "start": site.start, "end": site.end})
        return rows


def apply(check, node, evaluate, guard):
    """Substitute a checked equation only after establishing its domain."""
    program = check.program
    equations = program.equations
    if node.text not in equations.checked or node.text not in equations.values:
        check.unsupported(node, "an unchecked function in a proof")
    target = program.functions[node.text]
    if len(node.args)-1 != len(target.params):
        check.reject(node, "contract_type", f"expected {len(target.params)} arguments to {target.name}")
    # A finite dependency graph can still expand exponentially.
    check.expansions += 1
    if check.expansions > MAX_EXPANSIONS:
        check.reject(check.fn.node, "proof_limit", "too many equation expansions in one function")
    actual = {}
    for arg, (name, ty, _) in zip(node.args[1:], target.params, strict=True):
        value = evaluate(arg)
        if ty == "Bool":
            actual[name] = check.boolean(value, arg)
        else:
            actual[name] = check.integer(value, arg)
            if guard is not None:
                lo, hi = program.bounds[ty]
                fits = check.ops.And(lo <= value, value <= hi)
                check.prove(check.ops.Implies(guard, fits), arg, "contract_range",
                            f"argument {name} to {target.name} may be outside {ty}",
                            callee=target.name, outcome={name: value})
    if guard is not None:
        check.preconditions(node, target, actual, guard)
    # The definition was checked for all allowed inputs. As at an ordinary
    # call, reuse its definedness proof when substituting the arguments.
    previous = check.scope
    check.scope = target
    try:
        return check.expr(equations.values[target.symbol], actual, None, old=actual, expected=target.result)
    finally:
        check.scope = previous
