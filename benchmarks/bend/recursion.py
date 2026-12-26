"""A prototype: recursive functions in Slop's contracts. It isn't part of Slop.

Slop has such definitions since V43, but there the body of a function is its definition. It still refuses `ensures out==E` when E
uses the function itself. This wrapper around the real verifier allows it after a proof that the equation describes exactly one
function. An application such as sum(xs[0..i]) is an unknown number, and each unfolding of it is a plain fact. Nobody has proved
this wrapper sound. Its first version proved false claims, and results/recursion.json keeps those.

    python3 -m benchmarks.bend.recursion            check the programs in that file again
    python3 -m benchmarks.bend.recursion --plain    ask ./slop check instead, which refuses this spelling
    python3 -m benchmarks.bend.recursion [--no-z3] [--outcomes] --library NAME --file FILE
"""

from concurrent.futures import ThreadPoolExecutor
from importlib.util import find_spec
import sys
import tempfile

if "--help" in sys.argv[1:]:
    sys.exit(print(__doc__))
if not find_spec("z3"):
    sys.exit("This prototype runs inside the verifier and needs Z3. See GUIDE.md for setup.")

from lab import contracts, integer_kernel as kernel, integer_terms, proof_calls, replay_terms, storage
from .toolchain import ROOT, saved, slop


class Item:
    """An application of a recursive function, or an all(...) about some. An unknown stands for its value."""
    def __init__(self, value, target=None, **parts):
        self.__dict__.update(parts, value=value, target=target, proved=[], facts={})


class Definitions(proof_calls.Equations):
    """Let an equation use its own function. Every other circle of proofs is still refused."""
    def plan(self, program, runtime):
        program.definitions = {}  # Slop has its own rule now. It takes the body as the definition and refuses this spelling.
        every, numbers, self.rules, self.others = self.sites, set(program.bounds), {}, {}
        self.sites = {name: tuple(site for site in sites if site.text != name) for name, sites in every.items()}
        plan, self.sites = super().plan(program, runtime), every
        for name, sites in every.items():
            if own := [site for site in sites if site.text == name]:
                fn, rule = program.functions[name], proof_calls.equation(program.functions[name])
                header = [part.text for clause in (*fn.pre, *fn.measures) for part in proof_calls.preorder(clause)]
                types = {"borrowed": numbers, "values": {*numbers, "Bool", "Bytes"}}
                if (fn.effects or fn.template or rule is None or len(fn.measures) != 1 or name in header or len(plan[1].get(name, ())) > 1
                        or fn.result not in {*numbers, "Bool"} or any(ty not in types.get(mode, ()) for _, ty, mode in fn.params)):
                    program.reject(fn, own[0], "recursive_definition", "a recursive definition needs numbers or slices, no effects, "
                                   "ensures out==, one decreases clause and no other function in its recursion. Only ensures can use it")
                self.values[name], (self.rules[name],) = rule, [c for c in fn.post if any(side is rule for side in c.args[0].args)]
                self.others[name] = [c for c in fn.post if c is not self.rules[name]]
        return plan


class Check(contracts.Check):
    def __init__(self, program, fn):
        super().__init__(program, fn)
        self.items, self.named, self.known, self.memory, self.reads, self.sink, self.uses = {}, {}, {}, {}, [], None, 0
        self.defining, self.own, self.exact, self.plain = False, False, False, not getattr(program.equations, "others", None)

    def verify(self):
        """First show that the equation describes exactly one function, whatever the body does."""
        equations, fn = self.program.equations, self.fn
        if fn.symbol in equations.others:
            first = type(self)(self.program, fn)
            first.defining = equations.checked.add(fn.symbol) is None
            outcomes.inputs(first)
            first.rank, out = first.measure(fn, first.initial), first.fresh(fn.result, fn.node)
            first.predicate(equations.rules[fn.symbol], {**first.initial, "out": out}, first.initial, check_reads=True)
            self.obligations = first.obligations
        return super().verify()

    def prove(self, *claim, **details):
        """Facts need no proof here. A definition only shows that its own calls are allowed and get smaller."""
        if self.sink is None and (self.own or not self.defining):
            super().prove(*claim, **details)

    def state(self, build, sink=None):
        """Write a fact whose terms are known to be defined. The sink gets the applications in it."""
        before, self.sink = (self.sink, self.scope), [] if sink is None else sink
        try:
            return build()
        finally:
            self.sink, self.scope = before

    def access(self, node, base, bounds, path, logic):
        self.reads += [bounds[0]] if path is not None and node.kind != "slice" else []
        return super().access(node, base, bounds, path, logic)

    def expr(self, node, env, path, old=None, logic=None, expected=None):
        uses, value = self.uses, super().expr(node, env, path, old, logic, expected)
        claim = path is None and node.kind == "call" and node.args[0].text == "all" and self.uses > uses
        return self.everywhere(node, env, old, logic) if claim else value

    def apply(self, node, evaluate, logic, plain=proof_calls.apply):
        """An application in a contract, also one through a function parameter. The formula of any other function is put in."""
        if node.text not in self.program.equations.others:
            return plain(self, node, evaluate, logic)
        ops, own, self.own = self.ops, self.own, self.own or node.text == self.fn.symbol
        target, actual = proof_calls.arguments(self, node, evaluate, logic)
        if self.defining and target is self.fn and self.sink is None:
            rank = self.measure(target, actual)
            self.prove(ops.Implies(logic, ops.And(0 <= rank, rank < self.rank)), node, "recursive_decrease",
                       "a recursive call must decrease the measure", outcome={"before": self.rank, "after": rank})
        self.own = own
        return self.applied(target, actual, None if self.defining else logic).value

    def applied(self, target, actual, guard=None):
        key = target.symbol, *(self.encoded(part)[0] for value in actual.values() for part in (
            (value.data[0], value.start, value.length) if isinstance(value, contracts.Slice) else (value,)))
        if key not in self.items:
            name, kind = f"{target.base}@{len(self.items)}", self.ops.Bool if target.result == "Bool" else self.ops.Int
            self.named[name] = self.items[key] = Item(kind(name), target, name=name, actual=actual, domain=self.ops.Bool(name+"?"))
        self.uses += 1
        (self.items[key].proved if self.sink is None else self.sink).append((guard, self.items[key]))
        return self.items[key]

    def everywhere(self, node, env, old, logic):
        """Name an all(...), so that a question can use it at the few indices that matter. The ordinary rule has checked it."""
        ops, scope, env, (binding, body), name = self.ops, self.scope, dict(env), node.args[3].args, f"all{len(self.named)}"
        lo, hi = (self.integer(self.expr(part, env, None, old), part) for part in node.args[1:3])

        def at(index):
            self.scope, inside, before = scope, ops.And(lo <= index, index < hi), old if old is None else {**old, binding.text: index}
            return ops.Implies(inside, self.boolean(self.expr(body, {**env, binding.text: index}, None, before, inside), body))
        self.named[name] = Item(ops.Bool(name), index=ops.Int(f"{name}/fails"), lo=lo, hi=hi, at=lambda term: self.state(lambda: at(term)),
                                domain=ops.BoolVal(True) if logic is None else logic)
        return self.named[name].value

    def allowed(self, app):
        """The arguments have their types and meet the precondition. A slice of length -1 has no sum, and neither has byte(300)."""
        ops, bounds, tests = self.ops, self.program.bounds, []
        for (_, ty, _), value in zip(app.target.params, app.actual.values()):
            lo, hi = bounds.get(ty, (0, 0))
            if isinstance(value, contracts.Slice):
                if any(op in ("fill", "store", "lambda") for op, *_ in self.encoded(value.data[0])[2]):  # An input's cells have their type.
                    k, (low, high) = ops.Int("cell"), bounds[value.element]
                    cell = value.data[value.start+k]
                    tests.append(ops.ForAll(k, ops.Implies(ops.And(0 <= k, k < value.length), ops.And(low <= cell, cell <= high))))
                value, lo, hi = value.length, 0, bounds["usize"][1] if value.element == "u8" else storage.limit(bounds, value.element)
            tests += [lo <= value, value <= hi] if hi else []
        return ops.And(*tests, *self.state(lambda: [self.predicate(clause, app.actual, owner=app.target) for clause in app.target.pre]))

    def promise(self, app):
        """The other promises hold after the proof. During it, they hold for a smaller measure by induction."""
        ops, target, rank = self.ops, app.target, self.state(lambda: self.measure(app.target, app.actual))
        when = [app.domain, *([0 <= rank, rank < self.rank] if target is self.fn else [])]
        lo, hi = self.program.bounds.get(target.result, (0, 0))
        env, limits = {**app.actual, "out": app.value}, [lo <= app.value, app.value <= hi] if hi else []
        return ops.Implies(ops.And(*when), ops.And(*limits, *self.state(lambda: [
            self.predicate(clause, env, app.actual, owner=target) for clause in self.program.equations.others[target.symbol]])))

    def unfold(self, app):
        """The equation at these arguments. Its own calls are allowed, because the definition was checked."""
        ops, calls, target = self.ops, [], app.target
        fact = self.state(lambda: self.predicate(self.program.equations.rules[target.symbol], {**app.actual, "out": app.value},
                                                 app.actual, owner=target, guard=app.domain), calls)
        calls = [(guard, call) for guard, call in calls if guard is not None and (call.target is target or target is not self.fn)]
        app.heirs = {call for _, call in calls}
        return ops.And(ops.Implies(app.domain, fact), *[ops.Implies(ops.And(app.domain, guard), call.domain) for guard, call in calls])

    def congruent(self, a, b):
        """The same arguments give the same value. Slices are the same if their lengths and elements are."""
        ops, differ = self.ops, []
        for i, (x, y) in enumerate(zip(a.actual.values(), b.actual.values())):
            if isinstance(x, contracts.Slice):
                if self.encoded(x.data[x.start])[0] != self.encoded(y.data[y.start])[0]:
                    k = ops.Int(f"{a.name}/{b.name}/{i}")
                    differ.append(ops.And(0 <= k, k < x.length, x.data[x.start+k] != y.data[y.start+k]))
                x, y = x.length, y.length
            differ += [x != y] if self.encoded(x)[0] != self.encoded(y)[0] else []
        return ops.Or(*differ, a.value == b.value)

    def encoded(self, term):
        """Encode a term once. Return its value as a sum, so that i+1-1 and i are the same, the items in it and its operations."""
        key = id(term) if self.program.replaying else term.get_id()
        if key not in self.memory:
            claim, forms = term if self.ops.is_bool(term) else term == term, []
            nodes = replay_terms.encode([claim]) if self.program.replaying else integer_terms.encode([claim], ranges=True)[0]
            for op, *parts in nodes:
                each = [forms[part] if type(part) is int and op not in ("int", "bound") else part for part in parts]
                forms.append(kernel.linear({(): each[0]}, {}) if op == "int" else kernel.linear(*each) if op == "+" else
                             kernel.linear(*each, 1, -1) if op == "-" else kernel.linear({}, *each, 1, -1) if op == "neg" else
                             {(op, *(frozenset(part.items()) if type(part) is dict else part for part in each)): 1})
            items = [self.named[node[1]] for node in nodes if node[0] in ("Int", "Bool") and node[1] in self.named]
            self.memory[key] = frozenset(forms[-1 if claim is term else nodes[-2][1]].items()), items, nodes, term  # It keeps its number.
        return self.memory[key]

    def scan(self, *claims):
        return [item for claim in claims if self.named for item in self.encoded(claim)[1]]

    def add(self, *facts):
        self.known.update(dict.fromkeys(self.scan(*facts)))
        super().add(*facts)

    def support(self, question, mode, depth, trusted=()):
        """True facts about the items in a question. "goal" unfolds the items in the question itself. "reads" also uses an all(...)
        at the indices that the body reads, and "all" also unfolds the items in earlier facts. "example" has to settle every value."""
        ops, done, free, goals = self.ops, {}, set(), {}
        pool = {self.encoded(term)[0]: term for term in self.reads if self.named and mode != "goal"}

        def meet(found, goal, heirs=()):
            goals.update({item: goals.get(item) or goal or mode in ("all", "example") for item in found})
            free.update({item for item in found if item.target}.difference(heirs))

        def learn(item, kind, build, goal=False):
            if (item, kind) not in done and (kind in ("fails", "holds", "unfold", "domain") if mode == "example" else kind != "holds"):
                fact = done[item, kind] = item.facts[kind] = item.facts[kind] if kind in item.facts else build()
                meet([other for other in self.scan(fact) if other is not item], goal, item.heirs if kind == "unfold" else ())
        meet(self.known, False)
        meet(self.scan(*question), True)
        if goals and self.rank is not None and self.fn.symbol in self.program.equations.others:
            meet([self.state(lambda: self.applied(self.fn, self.initial))], True)  # The goal out==E is also about this one.
        for left in reversed(range(depth+1)):
            for item in list(goals):
                if item.target:
                    pool.update({self.encoded(value)[0]: value for value in item.actual.values() if ops.is_int(value)})
                elif goals[item]:
                    pool[self.encoded(item.index)[0]] = item.index
                    learn(item, "fails", lambda: ops.Or(item.value, ops.Not(item.at(item.index))), True)
                    learn(item, "holds", lambda: ops.Implies(item.value, ops.And(item.at(item.lo), item.at(item.lo+1))), True)
            for item in [item for item in goals if not item.target and (mode == "all" or not goals[item])]:
                for key, term in list(pool.items()):
                    learn(item, key, lambda: ops.Implies(item.value, item.at(term)))
            apps = [item for item in goals if item.target and not (self.defining and item.target is self.fn)]
            for i, app in enumerate(apps):
                for other in [other for other in apps[:i] if other.target is app.target]:
                    learn(app, other, lambda: self.congruent(app, other))
                learn(app, "promise", lambda: self.promise(app))
                if app in free:  # For a proof it's enough to know where the precondition was proved. An example needs it on every path.
                    guards = [guard for guard, _ in app.proved]
                    if mode == "example" or not guards or any(guard is None for guard in guards):
                        learn(app, "domain", lambda: app.domain == self.allowed(app))
                    else:
                        learn(app, len(guards), lambda: ops.Implies(ops.Or(*guards), app.domain))
                if left and goals[app]:
                    learn(app, "unfold", lambda: self.unfold(app), True)
        facts = list(done.values())
        if mode == "example":  # Whatever wasn't unfolded or looked at must not matter. An all(...) was looked at in two places.
            facts += [ops.Not(item.domain) for item in goals if (item, "unfold" if item.target else "holds") not in done]
            facts.append(ops.BoolVal(all((item, "domain") in done for item in free)))
            facts += [ops.Implies(item.value, item.hi <= item.lo+2) for item in goals if not item.target and item not in trusted]
        return facts

    def bounded(self, size):
        """No length or number is larger than this. For 0, all of them are 0, if that provably meets the precondition."""
        ops, trial, parts = self.ops, type(self)(self.program, self.fn), [getattr(part, "length", part) for part in self.initial.values()]
        limits = [part <= size if size else part == 0 for part in parts if ops.is_int(part)]
        try:
            for clause in () if size else self.fn.pre:
                trial.prove(ops.Implies(ops.And(*limits), trial.predicate(clause, self.initial)), clause, "unknown", "no example")
        except contracts.Rejected:
            limits = [ops.BoolVal(False)]
        return limits

    def model(self, test, site, *assumptions, **options):
        def ask(mode, depth, site, *limits, trusted=(), **options):
            facts = self.support((test, *assumptions), mode, depth, trusted)
            return super(Check, self).model(test, site, *facts, *assumptions, *limits, **options)

        def example(**options):
            """Small ones first, because a recursion ends in them. A body's facts hold in a real run."""
            for self.exact, size in [(2, 1), (3, 2), (5, 4), (2, 2**64), (1, 0)][:4 if proof else 5]:
                trusted = self.known if hasattr(self, "default") or not size else ()
                if (found := ask("example", self.exact, None, *self.bounded(size), trusted=trusted, **options)) is not None:
                    return found
            self.exact = False
        proof, answers = options.get("defer_failure"), []
        if options.get("diagnostic") or self.plain or proof and not (self.known or self.scan(test, *assumptions)):
            return ask("example" if self.exact else "all", self.exact or 1, site, **options)
        if not proof:
            if (found := example()) is None and site is not None and ask("all", 1, site) is not None:
                self.reject(site, "unknown", "this many unfoldings cannot confirm an example")
            return found
        for mode, depth in ("goal", 1), ("reads", 1), ("all", 1), ("all", 2):
            try:
                answers.append(ask(mode, depth, site, **options))
            except contracts.Rejected as error:  # Other facts may make it easier.
                problem = error
            if None in answers:
                return None
        if not answers:
            raise problem
        return (None if self.program.replaying else example(diagnostic=True)) or answers[-1]

    def counterexample(self, *parts):
        shown = super().counterexample(*parts)  # Say so if no example is known to be possible.
        return shown if self.exact or not self.items else {**shown, "witness": "contract", "replay": {"status": "unknown"}}


contracts.Check, proof_calls.Equations, proof_calls.apply = Check, Definitions, Check.apply  # The modules below copy them.
from lab import outcomes, verified  # noqa: E402


def plain():
    """Does Slop accept this spelling? Then it proves the right programs and refuses the wrong ones, for whatever reason."""
    def ask(program):
        with tempfile.NamedTemporaryFile("w", suffix=".slop") as file:
            print(*program["source"], sep="\n", file=file, flush=True)
            library = [] if program["function"] == "main" else ["--library", program["function"]]
            return slop("check", *library, file.name).status
    programs = saved("recursion")["programs"]
    with ThreadPoolExecutor(4) as pool:
        answers = dict(zip(programs, pool.map(ask, programs.values())))
    wanted = {name: 0 if program["verdict"] == "proved" else 1 for name, program in programs.items()}
    print(*(f"{name}: {'proved' if status == 0 else 'refused' if status == 1 else f'status {status}'}"
            f"{'' if status == wanted[name] else ', which is wrong'}" for name, status in answers.items()), sep="\n")
    good, bad = ([answers[name] == status for name, status in wanted.items() if status == value] for value in (0, 1))
    print(f"proved {sum(good)} of {len(good)} right programs, refused {sum(bad)} of {len(bad)} wrong ones")
    return 0 if all(good + bad) else 1


def main():
    launcher, wrong = [str(ROOT / "build/slopc"), str(ROOT)], 0
    if sys.argv[1:] == ["--plain"]:
        return plain()
    if sys.argv[1:]:
        sys.argv[1:1] = [*launcher, "check"]
        return verified.main()
    for name, program in saved("recursion")["programs"].items():
        with tempfile.NamedTemporaryFile("w", suffix=".slop") as file:
            print(*program["source"], sep="\n", file=file, flush=True)
            command = verified.command_for(*launcher, file.name, subject=program["function"])
            try:
                answer = verified.build_unit(command, library=program["function"] != "main") and "proved"
            except verified.Failure as error:
                answer = error.fields["code"]
        wrong += answer != program["verdict"]
        print(f"{name}: {answer}{'' if answer == program['verdict'] else ', which is wrong'}", flush=True)
    return f"{wrong} of these verdicts are wrong" if wrong else 0


if __name__ == "__main__":
    sys.exit(main())
