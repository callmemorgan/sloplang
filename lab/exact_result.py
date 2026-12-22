"""Prove that the checked source and a scalar export return the same value.

Checking a postcondition twice suffices only when it determines a unique
result. For weaker contracts compare the actual linked return with the
source checker's symbolic value for these exact arguments.
"""

from . import division_kernel, integer_kernel as kernel, integer_search, replay_terms
from .contracts import Check
from .proof_calls import equation


def unique(proof, fn):
    """Refute the existence of two permitted results for the same inputs."""
    program, ops = proof.spec.program, proof.ops
    facts = list(proof.domain)
    results = []
    for side in ("left", "right"):
        raw = ops.Int("machine_result_"+side)
        if fn.result == "Bool":
            facts.extend((0 <= raw, raw <= 1))
            out = raw != 0
        else:
            low, high = program.bounds[fn.result]
            facts.extend((low <= raw, raw <= high))
            out = raw
        results.append(raw)
        env = {**proof.inputs, "out": out}
        check = Check(program, fn)
        facts.extend(check.predicate(c, env, proof.inputs) for c in fn.post)
    facts.append(results[0] != results[1])
    try:
        if ops is replay_terms:
            nodes = replay_terms.encode(facts)
        else:
            from . import integer_terms
            nodes, _ = integer_terms.encode(facts, ranges=True)
        if any(op == "forall" for op, *_ in nodes):
            from . import linked_ranges
            return linked_ranges.answer(nodes, kernel.Budget()) is None
        problem = division_kernel.InstructionProblem(nodes, kernel.Budget())
        steps = integer_search.refutation(problem, kernel.Budget())
        division_kernel.InstructionProblem(nodes, kernel.Budget()).refute(steps, kernel.Budget())
        return True
    except kernel.Invalid:
        return False


class Expansion:
    """Compose loop-free checked equations in call order, including local writes."""

    def __init__(self, program):
        self.program = program
        self.ops = program.ops
        self.remaining = kernel.MAX_NODES

    def spend(self):
        self.remaining -= 1
        if self.remaining < 0:
            raise kernel.Unsupported("exact source result exceeds the expression budget")

    def name(self, term):
        ops = self.ops
        if ops is replay_terms:
            if term.op in ("Int", "Bool"):
                return term.args[0]
        elif ops.is_const(term) and term.decl().kind() == ops.Z3_OP_UNINTERPRETED:
            return term.get_id()
        return None

    def evaluate(self, fn, inputs, depth=0):
        self.spend()
        body = self.program.bodies.get(fn.symbol)
        if body is None or fn.symbol not in self.program.equations.checked or depth >= 64:
            raise kernel.Unsupported("missing body or excessive call depth")
        ops = self.ops
        formals = {}
        seen = set()

        def bind(slots, values):
            if slots.keys() != values.keys():
                raise kernel.Unsupported("different argument or result slots")
            for key, formal in slots.items():
                self.spend()
                value = values[key]
                if not ((ops.is_int(formal) and ops.is_int(value)) or
                        (ops.is_bool(formal) and ops.is_bool(value))):
                    raise kernel.Unsupported("expected scalar arguments and results")
                name = self.name(formal)
                if name is None or name in formals:
                    raise kernel.Unsupported("ambiguous formal argument")
                formals[name] = formal, value

        def close(term):
            # Substitute all arguments simultaneously. Values are closed
            # over machine inputs before entering another frame, where
            # the same local names can have entirely different meanings.
            if not (ops.is_int(term) or ops.is_bool(term)):
                raise kernel.Unsupported("expected a scalar expression")
            pending = [term]
            while pending:
                item = pending.pop()
                if ops is replay_terms:
                    if not ops.is_expr(item) or item.op in ("forall", "read", "select", "prefix"):
                        raise kernel.Unsupported("expected a scalar expression")
                    index = id(item)
                else:
                    if not ops.is_app(item):
                        raise kernel.Unsupported("expected an unquantified expression")
                    index = item.get_id()
                if index in seen:
                    continue
                self.spend()
                seen.add(index)
                name = self.name(item)
                if name is not None:
                    if name not in formals:
                        raise kernel.Unsupported("unbound auxiliary in source equation")
                elif ops is replay_terms:
                    if item.op not in ("int", "bool"):
                        pending.extend(item.args)
                else:
                    pending.extend(item.children())
            return ops.substitute(term, *formals.values())

        bind(body.inputs, inputs)
        # The caller's verified expressions already include their path
        # conditions. Replace the fresh results in those expressions,
        # keeping return values and writable parameters from the same call.
        for call in body.calls:
            actual = {k: close(v) for k, v in call.args.items()}
            changes = self.evaluate(call.target, actual, depth+1)
            bind(call.results, changes)
        return {k: close(v) for k, v in body.changes.items()}


def direct(program, fn, inputs):
    try:
        return Expansion(program).evaluate(fn, inputs)["out"]
    except kernel.Invalid:
        return None


def plan(proof, fn):
    if equation(fn) is not None:
        return "definition", None
    if unique(proof, fn):
        return "unique_contract", None
    result = direct(proof.spec.program, fn, proof.inputs)
    if result is None:
        from .codeproof import fail
        fail("code_result", f"cannot prove one exact return value for {fn.name}. "
             "Add a postcondition that determines the result for each input.", function=fn.name)
    return "body", result
