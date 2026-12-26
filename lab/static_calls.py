"""Resolve calls through stored, capture-free functions in a closed Slop unit."""

from dataclasses import dataclass

if __package__:
    from . import data_types, storage
    from .induction import preorder
else:
    import data_types
    import storage
    from induction import preorder


@dataclass(frozen=True, slots=True)
class Signature:
    file: int
    name: str
    params: tuple
    result: str
    effects: tuple

    def accepts(self, fn):
        # The source spelling in src:[u8] has the value type Bytes.
        params = tuple(t if mode == "values" else "Bytes" if (mode, t) == ("borrowed", "u8") else None
                       for _, t, mode in fn.params)
        return params == self.params and fn.result == self.result and set(fn.effects) <= set(self.effects)

    @classmethod
    def read(cls, item, node):
        if len(node.args) != 4 or node.args[1].kind != "callback_args" or node.args[3].kind != "effects":
            raise ValueError("invalid static function declaration")
        name, params, result, _ = node.args
        template, args = data_types.binding(item, name.text)
        family = template or name.text
        if not family.startswith(f"{item['file']}_"):
            raise ValueError("invalid static function type name")
        label = family.split("_", 1)[1]
        if template:
            label += "[" + ",".join(t for _, _, t in args) + "]"
        return cls(item["file"], label, tuple(p.text for p in params.args), result.text, tuple(item["effects"]))


@dataclass(frozen=True, slots=True, eq=False)
class Reference:
    """A nominal type and a choice among its providers, never a machine address."""
    ty: str
    tag: object
    labels: tuple

    def select(self, tag):
        return Reference(self.ty, tag, self.labels)


def scalar_expression(fn, bounds):
    # Lifted lambdas have no written contract. Reuse only a closed scalar
    # expression without user calls, locals, memory or control transfers.
    scalar = {"Bool", *bounds}
    if (not fn.symbol.startswith("0L") or fn.effects or fn.result not in scalar
            or any(t not in scalar or mode != "values" for _, t, mode in fn.params)):
        return False
    for term in preorder(fn.body):
        if term.kind == "call" and term.args[0].text in bounds:
            continue
        if term.kind not in ("NAME", "NUMBER", "CMP", "OP", "number", "yes", "no", "variable", "minus",
                             "complement", "negate", "add", "sub", "binary", "both", "either", "compare",
                             "branch") or term.ty and term.ty not in scalar:
            return False
    return True


def private_expression(fn, bounds):
    """A comparison or choice with no calls, effects, checks or local state."""
    if (fn.public or fn.template or fn.pre or fn.post or fn.measures or fn.effects
            or fn.body.kind not in ("compare", "branch", "both", "either", "negate")
            or fn.symbol.startswith("0L")):
        return False
    scalar = {"Bool", *bounds}
    return (fn.result in scalar and all(ty in scalar and mode == "values" for _, ty, mode in fn.params)
            and all(part.kind in ("NAME", "NUMBER", "CMP", "number", "yes", "no", "variable",
                                  "negate", "both", "either", "compare", "branch")
                    for part in preorder(fn.body)))


def substitute(check, fn, args):
    # The proof of this provider checked its body on its whole domain.
    # Simultaneous substitution preserves reads even for swapped arguments.
    if fn.symbol not in check.program.equations.checked:
        check.unsupported(fn.node, "an unchecked function expression")
    body = check.program.equation(fn)  # A cached helper has a verdict but no expression yet.
    ops = check.ops
    check.substituted = True
    result = ops.substitute(body.changes["out"], *((v, args[k]) for k, v in body.inputs.items()))
    # A known input can turn hundreds of bit expressions into one number.
    # Use only a syntactically closed expression, also during replay.
    if all(ops.is_int_value(x) or ops.is_true(x) or ops.is_false(x) for x in args.values()):
        return ops.simplify(result)
    return result


def mentioned(node):
    # In proof expressions the compiler resolves a visible function name
    # separately from its local spelling, even when no execution stores it.
    if node.kind == "variable" and node.text:
        yield node.text
    for part in node.args:
        yield from mentioned(part)


class Registry:
    def __init__(self, program, types):
        self.types = types
        self.expressions = {n for n, fn in program.functions.items() if scalar_expression(fn, program.bounds)}
        self.helpers = {n for n, fn in program.functions.items() if private_expression(fn, program.bounds)}
        self.sites = {}
        self.targets = {}
        self.names = {}
        self.labels = {}
        found = {ty: set() for ty in types}
        for name, fn in program.functions.items():
            for node in preorder(fn.body):
                if node.kind == "indirect_call":
                    sig = types.get(node.text)
                    if (sig is None or node.ty != sig.result or len(node.args) != len(sig.params)+1
                            or node.args[0].kind != "NAME"
                            or any(x.ty != t for x, t in zip(node.args[1:], sig.params, strict=True))):
                        raise ValueError("invalid indirect call signature")
                    self.sites.setdefault(name, []).append(node)
                if node.kind != "function_ref":
                    continue
                target = program.functions.get(node.text)
                sig = types.get(node.ty)
                if (not target or sig is None or len(node.args) != 1 or node.args[0].text != node.text
                        or not sig.accepts(target)):
                    raise ValueError("invalid function provider in proof input")
                found[node.ty].add(target.symbol)

        logical = set()
        if types:
            logical = {s for group in (program.functions, program.layouts) for decl in group.values()
                       for s in mentioned(decl.node) if s in program.functions}
        for ty, symbols in found.items():
            self.targets[ty] = tuple(sorted(symbols))
            # Extra names can occur on the right of a promised equality.
            # Keep those labels outside the domain of all runtime choices.
            extra = (s for s in sorted(logical-symbols) if types[ty].accepts(program.functions[s]))
            self.names[ty] = (*self.targets[ty], *extra)
            self.labels[ty] = tuple((program.functions[s].name, program.paths[program.functions[s].file])
                                    for s in self.names[ty])

    def check(self, program):
        # The set is closed at the program boundary. Every runtime value
        # originates at a checked reference, including lifted lambdas.
        # Refuse a use without a provider instead of proving an empty domain.
        for name, sites in self.sites.items():
            for site in sites:
                if not self.targets[site.text]:
                    program.reject(program.functions[name], site, "unsupported_proof",
                                   "no stored function of this type in the checked program")

    def cache_key(self):
        return [(ty, s.file, s.name, s.params, s.result, s.effects, self.targets[ty], self.names[ty])
                for ty, s in sorted(self.types.items())]

    def report(self, program):
        return [{"name": s.name, "file": program.paths[s.file], "effects": list(s.effects),
                 "targets": [{"name": n, "file": f} for n, f in self.labels[ty][:len(self.targets[ty])]]}
                for ty, s in self.types.items()]

    def takers(self, program):
        """The public functions that a file outside this program could pass a function of its own."""
        def holds(todo):
            seen = set()
            while todo:
                ty = todo.pop()
                if ty in self.types:
                    return True
                if ty is not None and ty not in seen:
                    seen.add(ty)
                    todo += (storage.element(ty), *data_types.cases(program, ty).values(),
                             *program.records.get(ty, {}).values())
            return False

        return [fn.name for fn in program.functions.values() if fn.file == 0 and (fn.public or fn in program.targets)
                and holds([ty for _, ty, _ in fn.params])]

    def reference(self, check, node, ty):
        if ty not in self.types or node.text not in self.names[ty]:
            check.reject(node, "contract_type", "expected a named provider of this static function type")
        index = self.names[ty].index(node.text)
        return Reference(ty, check.ops.IntVal(index), self.labels[ty])

    def arbitrary(self, check, site, ty, name):
        if not self.targets[ty]:
            check.unsupported(site, "a static function type without a provider in the checked program")
        tag = check.ops.Int(name)
        check.add(0 <= tag)
        if not check.strangers:
            check.add(tag < len(self.targets[ty]))
        # Otherwise each tag past the known names is another function, so two strangers can differ.
        return Reference(ty, tag, self.labels[ty])

    def call_count(self, fn, graph):
        # One source call may give rise to several guarded proof paths.
        return len(graph[fn.symbol])-sum(len(self.targets[n.text])-1 for n in self.sites.get(fn.symbol, ()))


def require(check, value, ty, node):
    if not isinstance(value, Reference) or value.ty != ty:
        check.reject(node, "contract_type", "expected the same static function type")
    return value


def invoke(check, node, env, path, merge):
    """Read the callee and arguments exactly once before any case split."""
    name, *args = node.args
    value = require(check, check.field(env, name), node.text, name)
    actual = [check.expr(arg, env, path) for arg in args]
    path = check.active(path)
    result = None
    # Each provider starts with the same caller state. Only the selected
    # contract applies. Join result and output streams on the same test.
    before = env.copy()
    for i, symbol in enumerate(check.program.static.targets[node.text]):
        target = check.program.functions[symbol]
        selected = value.tag == i
        taken = check.ops.And(path, selected)
        local = before.copy()
        params = {key: arg for (key, _, _), arg in zip(target.params, actual, strict=True)}
        out = check.invoke(node, target, params, {}, local, taken)
        result = out if i == 0 else merge(check.ops, selected, out, result)
        for stream in check.program.output.writes[target.symbol]:
            env[stream] = merge(check.ops, selected, local[stream], env[stream])
    return result
