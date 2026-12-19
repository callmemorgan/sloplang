"""Modular proofs over the checked trees from native Focus.

Contracts use mathematical integers. Every evaluated machine operation has
a separate range obligation. A call sees only a previously proved contract,
the result and parameter types, and the frame enforced by Slop's loan checker.
"""

import operator
from dataclasses import dataclass
from graphlib import CycleError, TopologicalSorter

import z3

OPTIONS = {"rlimit": 100_000, "random_seed": 0}
LOGIC = "QF_LIA"
COMPARE = {"<": operator.lt, ">": operator.gt, "<=": operator.le, ">=": operator.ge,
           "==": operator.eq, "!=": operator.ne}
ARITHMETIC = {"+": operator.add, "-": operator.sub, "*": operator.mul,
              "/": operator.truediv, "%": operator.mod}


class Rejected(Exception):
    def __init__(self, diagnostic):
        self.diagnostic = diagnostic
        super().__init__(diagnostic["message"])


@dataclass(frozen=True, slots=True)
class Node:
    kind: str
    start: int
    end: int
    ty: str
    text: str
    args: tuple

    @classmethod
    def read(cls, row):
        kind, start, end, ty, text, *children = row
        return cls(kind, start, end, ty, text, tuple(cls.read(item) for item in children))

    def calls(self):
        if self.kind in ("call", "implicit_call"):
            yield self.args[0].text
        for item in self.args:
            yield from item.calls()


@dataclass(frozen=True, slots=True)
class Function:
    file: int
    node: Node
    public: bool
    effects: list
    params: tuple
    result: str
    pre: tuple
    post: tuple

    @classmethod
    def read(cls, file, node, effects, public=False):
        _, groups, result, *clauses, _ = node.args
        params = tuple((name.text, group.args[-1].text, group.kind)
                       for group in groups.args for name in group.args[:-1])
        return cls(file, node, public, effects, params, result.text,
                   tuple(c for c in clauses if c.kind == "requires"),
                   tuple(c for c in clauses if c.kind == "ensures"))

    @property
    def symbol(self):
        return self.node.args[0].text

    @property
    def name(self):
        # The linker entry "main" is the only name without a module prefix.
        return self.symbol.split("_", 1)[-1]

    @property
    def body(self):
        return self.node.args[-1]

    def report(self, program, obligations, calls, vacuous):
        return {
            "name": self.name, "file": program.paths[self.file], "effects": self.effects,
            "guarantee": "contract" if self.post and not vacuous else "safety_only",
            "obligations": obligations, "calls": calls,
            **({"warning": "vacuous_postcondition"} if vacuous else {}),
        }


class Program:
    def __init__(self, data):
        if data.get("proof_ir") != 1 or data["usize_bits"] not in (32, 64):
            raise ValueError("unsupported native proof input")
        self.data = data
        self.limits = {f"u{n}": 2**n - 1 for n in (8, 16, 32, 64)}
        self.limits["usize"] = 2**data["usize_bits"] - 1
        self.paths = [item["path"] for item in data["modules"]]
        self.sources = [item["source"].encode() for item in data["modules"]]
        self.records = {}
        self.functions = {}
        self.bodies = {}
        for item in data["definitions"]:
            node = Node.read(item["node"])
            name = node.args[0].text
            if name in self.functions or name in self.records:
                raise ValueError("duplicate resolved name in proof input")
            if node.kind == "record":
                self.records[name] = {f.args[0].text: f.args[1].text for f in node.args[1:]}
            elif node.kind == "function":
                self.functions[name] = Function.read(item["file"], node, item["effects"], item.get("public", False))
            else:
                raise ValueError("unsupported declaration in proof input")
        self.target = self.functions[data["target"]]
        if self.target.file != 0 or self.target.name != data["name"]:
            raise ValueError("invalid target in proof input")

    def source(self, fn, node):
        return self.sources[fn.file][node.start:node.end].decode()

    def reject(self, fn, node, code, message, **extra):
        lo, hi = node.start, node.end
        prefix = self.sources[fn.file][:lo]
        line = 1 + prefix.count(b"\n") + prefix.count(b"\r") - prefix.count(b"\r\n")
        col = lo - max(prefix.rfind(b"\n"), prefix.rfind(b"\r"))
        info = dict(category="proof", code=code, message=message, function=fn.name,
                    file=self.paths[fn.file], start=lo, end=hi, file_span=[lo, hi],
                    line=line, column=col, revision=self.data["revision"], **extra)
        base, end = self.data["body"]
        if fn is self.target and base <= lo <= hi <= end:
            info["body"] = [lo - base, hi - base]
        raise Rejected(info)

    def verify(self, cache=None):
        if not self.target.post:
            self.reject(self.target, self.target.node.args[0], "missing_contract",
                        "the selected function needs an ensures clause")
        # Check every caller and every imported function, including code that
        # does not occur in the editor's compact view. Never assume a cycle.
        graph = {symbol: tuple(c for c in fn.body.calls() if c in self.functions)
                 for symbol, fn in self.functions.items()}
        reports = []
        self.bodies.clear()
        solver = {"z3": z3.get_version_string(), "logic": LOGIC, **OPTIONS}
        try:
            order = tuple(TopologicalSorter(graph).static_order())
        except CycleError as exc:
            fn = self.functions[exc.args[1][0]]
            self.reject(fn, fn.node.args[0], "recursive_call", "recursive calls need a termination proof")
        if cache is not None:
            cache.prepare(self, solver)
        for name in order:
            # Even a hit is conditional on *every* current callee having
            # passed first. A changed body cannot certify itself via a caller.
            fn = self.functions[name]
            prior = cache.lookup(self, fn, graph[name]) if cache is not None else None
            reports.append(prior if prior is not None else Check(self, fn).verify())
        return {
            "proved": self.target.name, "effects": self.target.effects,
            "obligations": sum(row["obligations"] for row in reports),
            "calls": sum(row["calls"] for row in reports), "functions": reports,
            "usize_bits": self.data["usize_bits"],
            "solver": solver,
        }


def values(model, value):
    if isinstance(value, dict):
        return {k: values(model, v) for k, v in value.items()}
    result = model.eval(value, model_completion=True)
    return z3.is_true(result) if z3.is_bool(result) else result.as_long()


def update(scope, path, value):
    """Copy the spine so old(...) and earlier arguments keep their values."""
    key, *tail = path
    if tail:
        child = scope[key].copy()
        update(child, tail, value)
        scope[key] = child
    else:
        scope[key] = value


def merge(test, yes, no):
    if isinstance(yes, dict):
        return {k: merge(test, v, no[k]) for k, v in yes.items()}
    return z3.If(test, yes, no)


@dataclass(frozen=True, slots=True)
class Call:
    guard: z3.BoolRef
    target: Function
    args: dict
    results: dict


@dataclass(frozen=True, slots=True)
class Body:
    inputs: dict
    changes: dict
    calls: list


class Replay:
    """Evaluate proved equations only to explain an already failed query.

    One model per invocation keeps formal arguments separate. Bind the same
    inputs as the original witness, then fill each active call's fresh slots
    from the callee body. Never add any of these facts to a proof solver.
    """

    def __init__(self, program, witness):
        self.program = program
        self.witness = witness
        self.difference = None
        self.remaining = 4096

    def spend(self):
        self.remaining -= 1
        if self.remaining < 0:
            raise ValueError("replay limit")

    def bind(self, dest, formals, src, actuals):
        for name, formal in formals.items():
            actual = actuals[name]
            if isinstance(formal, dict):
                self.bind(dest, formal, src, actual)
            else:
                self.spend()
                term = src.eval(actual)
                if not (z3.is_int_value(term) or z3.is_true(term) or z3.is_false(term)):
                    raise ValueError("incomplete replay")
                dest.update_value(formal, term)

    def calls(self, frame, calls, depth):
        if depth > 64:
            raise ValueError("replay depth")
        for call in calls:
            self.spend()
            active = frame.eval(call.guard)
            if z3.is_false(active):
                continue
            if not z3.is_true(active):
                raise ValueError("unknown call guard")
            if call.target.symbol not in self.program.bodies:
                # Cache hits have no equations. Rebuild only the bodies that
                # this failed witness visits, using today's checked trees.
                Check(self.program, call.target).verify()
            body = self.program.bodies[call.target.symbol]
            child = z3.Model()
            self.bind(child, body.inputs, frame, call.args)
            self.calls(child, body.calls, depth + 1)
            self.bind(frame, call.results, child, body.changes)
            if not depth and self.difference is None:
                allowed = values(self.witness, call.results)
                actual = values(frame, call.results)
                if allowed != actual:
                    self.difference = {
                        "callee": call.target.name, "file": self.program.paths[call.target.file],
                        "arguments": values(frame, call.args), "allowed": allowed, "computed": actual,
                    }

    def explain(self, initial, calls, condition):
        try:
            frame = z3.Model()
            self.bind(frame, initial, self.witness, initial)
            self.calls(frame, calls, 0)
            answer = frame.eval(condition)
            if z3.is_true(answer) or z3.is_false(answer):
                result = {"status": "reproduced" if z3.is_false(answer) else "not_reproduced"}
                if self.difference:
                    result["difference"] = self.difference
                return result
        except (Rejected, ValueError, RecursionError, z3.Z3Exception):
            # Even if reconstructing a cached callee runs out of solver
            # budget, keep the caller's original counterexample and error.
            pass
        return {"status": "unknown"}


class Check:
    def __init__(self, program, fn):
        self.program = program
        self.fn = fn
        self.solver = z3.SolverFor(LOGIC)
        self.solver.set(**OPTIONS)
        self.serial = 0
        self.obligations = 0
        self.calls = []
        self.initial = {}

    def reject(self, node, code, message, **extra):
        self.program.reject(self.fn, node, code, message, **extra)

    def unsupported(self, node, feature):
        self.reject(node, "unsupported_proof", f"cannot prove {feature} in this profile")

    def fresh(self, ty, site):
        if ty in self.program.records:
            return {name: self.fresh(t, site) for name, t in self.program.records[ty].items()}
        self.serial += 1
        if self.serial > 4096:
            self.reject(site, "proof_limit", "too many symbolic values")
        name = f"v{self.serial}"
        if ty == "Bool":
            return z3.Bool(name)
        if ty not in self.program.limits:
            self.unsupported(site, f"type {ty}")
        x = z3.Int(name)
        self.solver.add(0 <= x, x <= self.program.limits[ty])
        return x

    def model(self, test, site):
        result = self.solver.check(test)
        if result != z3.sat and result != z3.unsat:
            self.reject(site, "unknown", "solver could not decide this obligation",
                        detail=self.solver.reason_unknown())
        return self.solver.model() if result == z3.sat else None

    def prove(self, condition, node, code, message, *, args=None, outcome=None, **extra):
        self.obligations += 1
        model = self.model(z3.Not(condition), node)
        if model is None:
            return
        if args is not None:
            extra["arguments"] = values(model, args)
        if outcome is not None:
            extra["outcome"] = values(model, outcome)
        # A callee's contract can allow more than its particular body does.
        # Never present arbitrary allowed outputs as observed executions.
        abstract = [call.target.name for call in self.calls if values(model, call.guard)]
        if abstract:
            extra["contract_calls"] = abstract
            extra["replay"] = Replay(self.program, model).explain(self.initial, self.calls, condition)
        self.reject(node, code, message, inputs=values(model, self.initial),
                    witness="contract" if abstract else "input", **extra)

    def verify(self):
        f = self.fn
        if set(f.effects) - {"state"}:
            self.reject(f.node.args[0], "unsupported_effect", "proofs allow only local computation and state",
                        effects=f.effects)
        for name, ty, mode in f.params:
            if mode not in ("values", "exclusive"):
                self.unsupported(f.node.args[1], f"parameter mode {mode}")
            self.initial[name] = self.fresh(ty, f.node.args[1])
        for clause in f.pre:
            self.solver.add(self.predicate(clause, self.initial))
        if self.model(z3.BoolVal(True), f.node) is None:
            self.reject(f.pre[0] if f.pre else f.node, "empty_domain", "no input meets the precondition")

        # Would every well-typed outcome already satisfy this contract?
        # Check against arbitrary result and write slots, before using the
        # body. A vacuous postcondition cannot justify a behavioral claim.
        possible = self.initial.copy()
        for name, ty, mode in f.params:
            if mode == "exclusive":
                possible[name] = self.fresh(ty, f.node.args[1])
        if f.result != "Unit":
            possible["out"] = self.fresh(f.result, f.node.args[2])
        promise = z3.And(*[self.predicate(c, possible, self.initial) for c in f.post])
        vacuous = bool(f.post) and self.model(z3.Not(promise), f.post[0]) is None

        env = self.initial.copy()
        result = self.body(f.body, env, z3.BoolVal(True), f.result != "Unit")
        after = {name: env[name] for name in self.initial}
        changes = {key: env[key] for key, _, mode in f.params if mode == "exclusive"}
        if f.result != "Unit":
            after["out"] = changes["out"] = result
        for clause in f.post:
            self.prove(self.predicate(clause, after, self.initial), clause, "postcondition",
                       "the result can violate the postcondition", goal=self.program.source(f, clause),
                       outcome=changes)
        self.program.bodies[f.symbol] = Body(self.initial, changes, self.calls)
        return f.report(self.program, self.obligations, len(self.calls), vacuous)

    def predicate(self, clause, env, old=None):
        return self.boolean(self.expr(clause.args[0], env, None, old), clause)

    def boolean(self, value, node):
        if not z3.is_bool(value):
            self.reject(node, "expected_bool", "expected a Boolean condition")
        return value

    def integer(self, value, node):
        if not z3.is_int(value):
            self.reject(node, "expected_integer", "expected an integer")
        return value

    def field(self, env, name):
        if not isinstance(env, dict) or name.text not in env:
            self.reject(name, "unknown_name", f"unknown name {name.text}")
        return env[name.text]

    def path(self, node):
        if node.kind in ("variable", "field", "length", "borrow_mut"):
            return [arg.text for arg in node.args]
        if node.kind == "project":
            return self.path(node.args[0]) + [node.args[1].text]
        self.reject(node, "expected_place", "expected a variable or record field")

    def expr(self, node, env, path, old=None):
        # None is contract logic. A Boolean guard (even false) is machine code.
        k, a = node.kind, node.args
        if (path is not None and node.ty and node.ty not in ("Bool", "Unit")
                and node.ty not in self.program.limits and node.ty not in self.program.records):
            self.unsupported(node, f"type {node.ty}")

        def evaluate(part, guard=path):
            return self.expr(part, env, guard, old)

        if k == "number":
            digits = a[0].text.lstrip("0") or "0"
            if len(digits) > 20 or int(digits) >= 2**64:
                self.reject(node, "literal_out_of_range", "integer literal exceeds u64")
            return z3.IntVal(digits)
        if k in ("yes", "no"):
            return z3.BoolVal(k == "yes")
        if k == "variable":
            return self.field(env, a[0])
        if k in ("field", "length", "project"):
            if (path is None and k == "field" and a[0].text not in env
                    and a[0].text in self.program.limits and a[1].text == "max"):
                return z3.IntVal(self.program.limits[a[0].text])
            base = evaluate(a[0]) if k == "project" else self.field(env, a[0])
            return self.field(base, a[1])
        if k == "call" and path is None:
            if a[0].text != "old" or len(a) != 2:
                self.unsupported(node, "calls inside a contract")
            if old is None:
                self.reject(node, "old_outside_ensures", "old is available only in ensures")
            self.path(a[1])
            return self.expr(a[1], old, None)
        if k in ("call", "implicit_call") and path is not None:
            return self.call(node, env, path)
        if k == "negate":
            return z3.Not(self.boolean(evaluate(a[0]), a[0]))
        if k == "branch" and len(a) == 3:
            test = self.boolean(evaluate(a[0]), a[0])
            yes = evaluate(a[1], None if path is None else z3.And(path, test))
            no = evaluate(a[2], None if path is None else z3.And(path, z3.Not(test)))
            if path is None and (isinstance(yes, dict) or isinstance(no, dict) or yes.sort() != no.sort()):
                self.reject(node, "contract_type", "expected matching scalar branch types")
            return merge(test, yes, no)
        if k in ("both", "either"):
            left = self.boolean(evaluate(a[0]), a[0])
            guard = left if k == "both" else z3.Not(left)
            right = self.boolean(evaluate(a[1], None if path is None else z3.And(path, guard)), a[1])
            return z3.And(left, right) if k == "both" else z3.Or(left, right)
        if k == "compare":
            left = evaluate(a[0])
            facts = []
            for op, term in zip(a[1::2], a[2::2]):
                right = evaluate(term)
                if not (z3.is_int(left) and z3.is_int(right) or
                        op.text in ("==", "!=") and z3.is_bool(left) and z3.is_bool(right)):
                    self.reject(op, "contract_type", "expected comparable scalar values")
                facts.append(COMPARE[op.text](left, right))
                left = right
            return z3.And(*facts)
        if k in ("add", "sub", "binary"):
            op = a[1].text if k == "binary" else "+" if k == "add" else "-"
            if op == "==>" and path is None:
                return z3.Implies(self.boolean(evaluate(a[0]), a[0]), self.boolean(evaluate(a[2]), a[2]))
            left = self.integer(evaluate(a[0]), a[0])
            right = self.integer(evaluate(a[-1]), a[-1])
            if op in ("*", "/", "%") and a[-1].kind != "number":
                self.unsupported(node, f"{op} without a literal right operand")
            if op in ("/", "%") and right.as_long() == 0:
                self.reject(a[-1], "zero_divisor", "expected a positive literal divisor")
            if op not in ARITHMETIC:
                self.unsupported(node, f"operator {op}")
            value = ARITHMETIC[op](left, right)
            if path is not None:
                self.range_check(node, value, path)
            return value
        self.unsupported(node, k)

    def range_check(self, node, value, path):
        if node.ty not in self.program.limits:
            self.unsupported(node, f"arithmetic on {node.ty}")
        fits = z3.And(0 <= value, value <= self.program.limits[node.ty])
        self.prove(z3.Implies(path, fits), node, "out_of_range", f"operation can leave the {node.ty} range",
                   outcome={"value": value})

    def call(self, node, env, path):
        name, *args = node.args
        symbol = name.text
        if symbol in self.program.limits and len(args) == 1:
            value = self.integer(self.expr(args[0], env, path), args[0])
            self.range_check(node, value, path)
            return value
        if symbol in self.program.records:
            return {field: self.expr(arg, env, path)
                    for field, arg in zip(self.program.records[symbol], args, strict=True)}
        target = self.program.functions.get(symbol)
        if target is None:
            self.unsupported(name, f"call to {symbol}")
        if node.kind == "implicit_call":
            args.insert(0, None)
        actual, writes = {}, {}
        for (param, _, mode), arg in zip(target.params, args, strict=True):
            if arg is None:
                actual[param] = env["self"]
            elif mode == "exclusive":
                place = self.path(arg)
                value = env
                for key in place:
                    value = value[key]
                actual[param] = value
                writes[param] = place
            else:
                actual[param] = self.expr(arg, env, path)
        for clause in target.pre:
            self.prove(z3.Implies(path, self.predicate(clause, actual)), node, "precondition",
                       f"call may violate {target.name}'s precondition", args=actual,
                       callee=target.name, contract_file=self.program.paths[target.file],
                       goal=self.program.source(target, clause))

        # Only these slots may change. Native checking has already established
        # that the mutable paths do not overlap, including nested fields.
        after = actual.copy()
        for param, ty, _ in target.params:
            if param in writes:
                after[param] = self.fresh(ty, node)
                update(env, writes[param], after[param])
        if target.result != "Unit":
            after["out"] = self.fresh(target.result, node)
        for clause in target.post:
            self.solver.add(z3.Implies(path, self.predicate(clause, after, actual)))
        results = {key: after[key] for key in writes}
        if "out" in after:
            results["out"] = after["out"]
        self.calls.append(Call(path, target, actual, results))
        return after.get("out")

    def body(self, node, env, path, returns):
        if node.kind == "block":
            local = env.copy()
            statements = node.args[:-1] if returns else node.args
            for item in statements:
                self.body(item, local, path, False)
            result = self.expr(node.args[-1], local, path) if returns else None
            for name in env:
                env[name] = local[name]
            return result
        if returns:
            return self.expr(node, env, path)
        if node.kind == "branch":
            test = self.boolean(self.expr(node.args[0], env, path), node.args[0])
            yes, no = env.copy(), env.copy()
            self.body(node.args[1], yes, z3.And(path, test), False)
            if len(node.args) == 3:
                self.body(node.args[2], no, z3.And(path, z3.Not(test)), False)
            for key in env:
                env[key] = merge(test, yes[key], no[key])
        elif node.kind in ("bind", "typed_bind", "mutable", "typed_mutable", "assign"):
            env[node.args[0].text] = self.expr(node.args[-1], env, path)
        elif node.kind == "store":
            update(env, self.path(node.args[0]), self.expr(node.args[1], env, path))
        elif node.kind in ("call", "implicit_call"):
            self.call(node, env, path)
        elif node.kind != "unit":
            self.unsupported(node, node.kind)
