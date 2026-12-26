"""Use checked equations and lemmas without executing a user function."""

from dataclasses import replace

if __package__:
    from . import definitions, static_calls
    from .induction import PROOF_ONLY, preorder, proof_order
else:
    import definitions
    import static_calls
    from induction import PROOF_ONLY, preorder, proof_order


MAX_EXPANSIONS = 4096
OWN_CONTRACT = ("{0} cannot use itself in its own contract. Make its body say what it means, as in "
                "if n==0 then 0 else {0}(n-1)+1. Then move this code to a second function that promises out=={0}(..)")


def uses_result(node):
    """Does this part of an ensures clause mention out? A field can have that name too."""
    if node.kind == "NAME":
        return node.text == "out"
    member = node.kind in ("field", "length", "project")
    return any(uses_result(part) for i, part in enumerate(node.args) if not (member and i))


def equation(fn):
    """Return a defining equation's other side, independent of out."""
    for clause in fn.post:
        term = clause.args[0]
        if term.kind == "compare" and len(term.args) == 3 and term.args[1].text == "==":
            a, _, b = term.args
            for result, value in ((a, b), (b, a)):
                if result.kind == "variable" and result.args[0].text == "out" and not uses_result(value):
                    return value
    return None


class Equations:
    """Keep executable edges distinct from proof dependencies."""

    def __init__(self, functions, static):
        self.header = {}
        self.sites = {}
        self.choices = {}
        for symbol, fn in functions.items():
            types = {name: ty for name, ty, _ in fn.params if ty in static.types}
            if fn.result in static.types:
                types["out"] = fn.result
            if static.types:
                for n in preorder(fn.body):
                    if n.kind in ("bind", "typed_bind", "mutable", "typed_mutable") and n.ty in static.types:
                        key = n.args[0].text
                        if types.setdefault(key, n.ty) != n.ty:
                            types[key] = None  # ambiguous across disjoint scopes
            header = tuple(site for n in fn.node.args[3:-1]
                           for site in self.applications(n, types, static, True))
            self.header[symbol] = tuple(site.text for site in header)
            self.sites[symbol] = header + tuple(self.applications(fn.body, types, static, False))
        self.values = {}
        self.lemmas = set()
        self.checked = set()
        self.order = ()

    def applications(self, node, types, static, logical):
        # A logical call through a parameter depends on every possible
        # provider equation. Keep each edge, even when no invocation runs.
        if node.kind == "proof_call":
            yield node
        elif logical and node.kind == "call" and node.args[0].kind == "NAME":
            ty = types.get(node.args[0].text)
            if ty and static.targets[ty]:
                sites = tuple(replace(node, kind="proof_dispatch", text=s, ty=ty) for s in static.targets[ty])
                self.choices[id(node)] = ty, sites
                yield from sites
        for part in node.args:
            yield from self.applications(part, types, static, logical or node.kind in PROOF_ONLY)

    def plan(self, program, runtime):
        self.checked.clear()
        self.values.clear()
        scalar = set(program.bounds) | {"Bool"}
        elements = program.bounds.keys() | (program.storage or {}).get("record_widths", {}).keys()

        def pure(fn):
            return (not fn.effects and not program.output.used[fn.symbol]
                    and all((mode == "values" and (ty in scalar or ty == "Bytes")) or
                            (mode == "borrowed" and ty in elements)
                            for _, ty, mode in fn.params))

        # A lemma is a property of its inputs. Classify the declaration
        # the same way when focused on its own or imported by a caller.
        self.lemmas = {name for name, fn in program.functions.items()
                       if name != "main" and not fn.template and fn.result == "Unit" and fn.post and pure(fn)}
        order, recursive, layers = proof_order(runtime)
        for name, d in program.definitions.items():
            if d.problem:
                program.reject(d.fn, d.problem[0], "unsupported_proof", d.problem[1])
            for symbol in runtime[name]:
                if symbol not in program.definitions:
                    self.values[symbol] = equation(program.functions[symbol])
        if not any(self.sites.values()):
            self.order = order
            return order, recursive, layers

        combined = {}
        for symbol, sites in self.sites.items():
            caller = program.functions[symbol]
            for site in sites:
                target = program.functions.get(site.text)
                direct = site.kind == "proof_call"
                if (not target or target.template or target.symbol == "main" or
                        not site.args or site.args[0].kind != "NAME" or
                        direct and (site.args[0].text != target.base or
                                    not target.public and caller.file != target.file)):
                    program.reject(caller, site, "proof_reference", "invalid function reference in a proof")
            combined[symbol] = runtime[symbol] + tuple(site.text for site in sites)
        self.order, groups, _ = proof_order(combined)
        # Recursive executable calls have their own termination rule.
        # Each proof dependency needs a previously verified body.
        for symbol, sites in self.sites.items():
            if not sites:
                continue
            caller = program.functions[symbol]
            # A Unit lemma is a statement. It has no value to substitute
            # in a larger expression, even inside another prove statement.
            statements = {id(n.args[0]) for n in preorder(caller.body) if n.kind == "prove"}
            for site in sites:
                target = program.functions[site.text]
                if target.symbol in groups.get(symbol, ()):
                    own = target is caller and sites.index(site) < len(self.header[symbol])
                    program.reject(caller, site, "unsupported_proof", OWN_CONTRACT.format(target.base) if own else
                                   "a proof call would be circular",
                                   callee=target.name,
                                   cycle=[program.functions[s].name for s in groups[symbol]],
                                   cycle_files=[program.paths[program.functions[s].file] for s in groups[symbol]])
                if site.kind == "proof_dispatch":
                    if target.symbol in program.definitions:
                        program.reject(caller, site, "unsupported_proof", f"a contract cannot use {target.name} yet, "
                                       "because it calls itself and is stored in a value")
                    if program.static.types[site.ty].effects or target.result == "Unit":
                        program.reject(caller, site, "unsupported_proof",
                                       "a stored proof call needs a pure function type and a scalar result")
                if not pure(target):
                    program.reject(caller, site, "unsupported_proof",
                                   "a proof call needs a pure function taking scalars, bytes or read-only slices "
                                   "of integers or plain records",
                                   callee=target.name)
                if target.result == "Unit":
                    if id(site) not in statements:
                        program.reject(caller, site, "unsupported_proof",
                                       "use a Unit lemma directly after prove", callee=target.name)
                    if not target.post:
                        program.reject(caller, site, "missing_contract",
                                       "a lemma needs an ensures clause", callee=target.name)
                elif target.result not in scalar:
                    program.reject(caller, site, "unsupported_proof",
                                   "a proof expression needs an integer or Boolean result", callee=target.name)
                elif target.symbol not in self.values and target.symbol not in program.definitions:
                    definition = target.body if target.symbol in program.static.expressions else equation(target)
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
                         "kind": ("lemma" if target.symbol in self.lemmas else
                                  "definition" if target.symbol in program.definitions else "equation"),
                         "file": program.paths[fn.file], "start": site.start, "end": site.end})
        return rows


def arguments(check, node, evaluate, guard):
    """Check every argument and precondition before using a proved promise."""
    program = check.program
    if node.text not in program.equations.checked:
        check.unsupported(node, "an unchecked function in a proof")
    target = program.functions[node.text]
    if len(node.args)-1 != len(target.params):
        check.reject(node, "contract_type", f"expected {len(target.params)} arguments to {target.name}")
    # A finite dependency graph can still expand exponentially.
    check.expansions += 1
    if check.expansions > MAX_EXPANSIONS:
        check.reject(check.fn.node, "proof_limit", "too many proof calls in one function")
    actual = {}
    for arg, (name, ty, mode) in zip(node.args[1:], target.params, strict=True):
        value = evaluate(arg)
        if mode == "borrowed" or ty == "Bytes":
            element = ty if mode == "borrowed" else "u8"
            actual[name] = check.proof_slice(value, element, arg, guard, target, name)
        elif ty == "Bool":
            actual[name] = check.boolean(value, arg)
        else:
            actual[name] = check.integer(value, arg)
            if guard is not None:
                fits = check.words.fits(value, *program.bounds[ty])
                check.prove(check.ops.Implies(guard, fits), arg, "contract_range",
                            f"argument {name} to {target.name} may be outside {ty}",
                            callee=target.name, outcome={name: value})
    if guard is not None:
        # A precondition always has to hold, wherever the call stands in its claim.
        polarity, check.polarity = check.polarity, None if check.polarity is None else 1
        check.preconditions(node, target, actual, guard)
        check.polarity = polarity
    return target, actual


def use_lemma(check, stmt, env, guard):
    """A proved input property holds only for these arguments on this path."""
    site = stmt.args[0]
    if site.kind != "proof_call" or site.text not in check.program.equations.lemmas:
        return False
    local = env | check.ghosts
    check.callee(site, local)

    def evaluate(arg):
        return check.expr(arg, local, None, check.initial, guard)

    target, actual = arguments(check, site, evaluate, guard)
    for clause in target.post:
        fact = check.predicate(clause, actual, actual, owner=target)
        check.add(check.ops.Implies(guard, fact))
    return True


def dispatch(check, node, env, evaluate, guard):
    """Check dynamic preconditions only along their selecting paths."""
    ty, sites = check.program.equations.choices[id(node)]
    key = node.args[0]
    ref = static_calls.require(check, check.field(env, key), ty, key)
    args = {id(arg): evaluate(arg) for arg in node.args[1:]}
    result = None
    for i, site in enumerate(sites):
        selected = ref.tag == i
        path = None if guard is None else check.ops.And(guard, selected)
        value = apply(check, site, lambda arg: args[id(arg)], path)
        result = value if i == 0 else check.ops.If(selected, value, result)
    return result


def apply(check, node, evaluate, guard):
    """Substitute a checked equation only after establishing its domain."""
    equations = check.program.equations
    if node.text not in equations.values and node.text not in check.program.definitions:
        check.unsupported(node, "a proof call without a defining equation")
    target, actual = arguments(check, node, evaluate, guard)
    if target.symbol in check.program.definitions:
        return definitions.apply(check, node, actual, guard)
    if target.symbol in check.program.static.expressions:
        return static_calls.substitute(check, target, actual)
    return check.equation(target, actual)
