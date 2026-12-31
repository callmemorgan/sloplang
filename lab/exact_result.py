"""Prove that the checked source and a scalar export return the same value.

Checking a postcondition twice suffices only when it determines a unique
result. For weaker contracts compare the actual linked return with the
source checker's symbolic value for these exact arguments.
"""

from dataclasses import replace

from . import division_kernel, integer_kernel as kernel, replay_terms, slice_terms
from .address_ranges import instance, outermost
from .contracts import Check, Marker, Option, Outcome, Slice, Union
from .data_types import Product
from .proof_calls import equation


def typed(program, ops, element, data):
    """Every cell holds a value of its type. The type checker promises this of each write."""
    low, high = program.bounds[element]
    i = ops.Int("cell")
    return ops.ForAll(i, ops.And(low <= data[i], data[i] <= high))


def permitted(proof, fn):
    """Two outcomes that the contract allows for the same inputs, with what is known about them.

    An outcome is the result and the final contents of each writable slice.
    """
    program, ops = proof.spec.program, proof.ops
    known = list(proof.arguments)
    elements = {name: ty for name, ty, mode in fn.params if mode == "exclusive_slice"}
    # A contract knows a slice only by its bytes and length. Ranges of one
    # memory are a special case, so leave their addresses out.
    kinds = {name: ty for name, ty, mode in fn.params if mode in ("borrowed", "exclusive_slice")}
    inputs = {name: Slice(kinds.get(name, value.element), ops.Array("source_"+name, ops.IntSort(), ops.IntSort()),
                          ops.IntVal(0), value.length, [], fixed=name in elements)
              if isinstance(value, Slice) else value for name, value in proof.inputs.items()}
    # The old contents can bound the new ones, as in dst[i]==old(dst[i]).
    known.extend(typed(program, ops, ty, inputs[name].data) for name, ty in elements.items())
    check = Check(program, fn)
    known.extend(check.predicate(clause, inputs) for clause in fn.pre)
    results, finals, sides = [], [], []
    for side in ("left", "right"):
        facts, after = [], {}
        sides.append(facts)
        finals.append(after)
        for name, ty in elements.items():
            data = ops.Array(f"final_{name}_{side}", ops.IntSort(), ops.IntSort())
            facts.append(typed(program, ops, ty, data))
            after[name] = replace(inputs[name], data=data)
        if fn.result == "Unit":
            check = Check(program, fn)
            facts.extend(check.predicate(c, {**inputs, **after}, inputs) for c in fn.post)
            continue
        raw = ops.Int("machine_result_"+side)
        if fn.result == "Bool":
            facts.extend((0 <= raw, raw <= 1))
            out = raw != 0
        else:
            low, high = program.bounds[fn.result]
            facts.extend((low <= raw, raw <= high))
            out = raw
        results.append(raw)
        check = Check(program, fn)
        facts.extend(check.predicate(c, {**inputs, **after, "out": out}, inputs) for c in fn.post)

    def same():
        # Only the solver minds when a term is built, so build these last.
        i = ops.Int("element")
        for name in elements:
            x, y = (side[name].data[i] for side in finals)
            yield ops.ForAll(i, ops.Implies(ops.And(0 <= i, i < inputs[name].length), x == y))

    return known, sides, results, same()


def unique(proof, fn):
    """Refute the existence of two permitted outcomes for the same inputs."""
    ops, elements = proof.spec.program.ops, any(mode == "exclusive_slice" for *_, mode in fn.params)
    known, (left, right), results, finals = permitted(proof, fn)
    both = [*known, *left, *right]
    # Ask about one part of the outcome at a time.
    if results:
        a, b = results
        # A search for the first match often needs to know which offset is smaller. Try each order.
        if not refutes(ops, [*both, a != b], focused=bool(elements)):
            # Either result could come first. Each range also holds at
            # both of the candidate offsets whenever that range is true.
            here = [ops.Implies(c, instance(ops, c, n)) for c in outermost(ops, ops.And(*both)) for n in results]
            for one, other, smaller in ((left, right, a < b), (right, left, b < a)):
                facts = [*known, *one, *other, smaller]
                if not (refutes(ops, facts, focused=bool(elements)) or
                        here and refutes(ops, [*facts, *here], focused=bool(elements))):
                    return False
    return all(refutes(ops, [*both, ops.Not(same)], focused=True) for same in finals)


def refutes(ops, facts, *, focused=False):
    """Use only an independently checked contradiction."""
    from . import integer_search
    try:
        if ops is replay_terms:
            nodes = replay_terms.encode(facts)
        else:
            from . import integer_terms
            nodes, _ = integer_terms.encode(facts, ranges=True)
        from . import linked_ranges
        if linked_ranges.needed(nodes):
            try:
                return linked_ranges.answer(nodes, kernel.Budget(), focused=focused) is None
            except kernel.Unsupported:
                if not focused:
                    raise
                # A result and a write can constrain each other. Try the
                # full range search if the focused one ran out of work.
                return linked_ranges.answer(nodes, kernel.Budget()) is None
        nodes = slice_terms.lower(nodes)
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
        self.auxiliaries = []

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

    def visit(self, left, right, leaf):
        """Pair the leaves of two identically shaped source values."""
        self.spend()
        ops = self.ops
        if ((ops.is_int(left) and ops.is_int(right)) or
                (ops.is_bool(left) and ops.is_bool(right))):
            return leaf(left, right)
        if type(left) is not type(right):
            raise kernel.Unsupported("different source value types")
        if left is None or isinstance(left, Marker) and left == right:
            return left
        if isinstance(left, (Product, Option, Union)) and left.ty != right.ty:
            raise kernel.Unsupported("different source declarations")

        def pair(a, b):
            return self.visit(a, b, leaf)

        if isinstance(left, dict):
            if left.keys() != right.keys():
                raise kernel.Unsupported("different argument or result slots")
            fields = {key: pair(item, right[key]) for key, item in left.items()}
            return Product(left.ty, fields) if isinstance(left, Product) else fields
        if isinstance(left, Option):
            return Option(left.ty, pair(left.present, right.present), pair(left.payload, right.payload))
        if isinstance(left, Outcome):
            return Outcome(pair(left.ok, right.ok), pair(left.success, right.success), pair(left.error, right.error))
        if isinstance(left, Union) and tuple(left.slots) == tuple(right.slots):
            return Union(left.ty, pair(left.tag, right.tag), pair(left.slots, right.slots))
        raise kernel.Unsupported("unsupported value in a source equation")

    def auxiliary(self, term):
        # One arbitrary value per unused slot per invocation. No caller
        # or callee contract is assumed to constrain these symbols.
        ops = self.ops
        name = f"source_aux_{len(self.auxiliaries)}"
        if ops.is_int(term):
            fresh, fixed = ops.Int(name), ops.IntVal(0)
        elif ops.is_bool(term):
            fresh, fixed = ops.Bool(name), ops.BoolVal(False)
        else:
            raise kernel.Unsupported("unsupported auxiliary in source equation")
        self.auxiliaries.append((fresh, fixed))
        return fresh

    def evaluate(self, fn, inputs, depth=0):
        self.spend()
        if fn.symbol not in self.program.equations.checked or depth >= 64:
            raise kernel.Unsupported("unchecked function or excessive call depth")
        if fn.symbol not in self.program.bodies and fn.symbol not in self.program.cached:
            raise kernel.Unsupported("missing body")
        body = self.program.equation(fn)
        ops = self.ops
        formals = {}
        seen = set()

        def bind(formal, value):
            name = self.name(formal)
            if name is None or name in formals:
                raise kernel.Unsupported("ambiguous formal argument")
            formals[name] = formal, value

        def close(term, _):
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
                        formals[name] = item, self.auxiliary(item)
                elif ops is replay_terms:
                    if item.op not in ("int", "bool"):
                        pending.extend(item.args)
                else:
                    pending.extend(item.children())
            return ops.substitute(term, *formals.values())

        self.visit(body.inputs, inputs, bind)
        # The caller's verified expressions already include their path
        # conditions. Replace the fresh results in those expressions,
        # keeping return values and writable parameters from the same call.
        for call in body.calls:
            actual = self.visit(call.args, call.args, close)
            changes = self.evaluate(call.target, actual, depth+1)
            self.visit(call.results, changes, bind)
        return self.visit(body.changes, body.changes, close)

    def filled(self, fn, inputs, parts=()):
        """The result, and the same one with a fixed value in every arbitrary slot."""
        raw = self.evaluate(fn, inputs)["out"]
        if not self.auxiliaries:
            return raw, raw
        # A None, Err or untaken arm can leave a symbolic payload in a
        # conditional expression. Ask if *any* values for such slots can
        # differ from one fixed filling, for the very same input words.
        words = [(word, word) for word, _ in parts]
        return raw, self.ops.substitute(raw, *words, *self.auxiliaries)

    def result(self, fn, inputs, *, parts=(), domain=()):
        """Prove that the result does not depend on arbitrary slots."""
        raw, fixed = self.filled(fn, inputs, parts)
        changed = not raw.eq(fixed)
        if changed and not refutes(self.ops, [*domain, raw != fixed]):
            raise kernel.Unsupported("could not eliminate an arbitrary value")
        return fixed, changed


def direct(proof, fn):
    try:
        promised = [] if proof.promised is None else [proof.promised]
        value, checked = Expansion(proof.spec.program).result(
            fn, proof.inputs, parts=proof.parts, domain=[*proof.domain, *promised])
        if checked:
            counted(proof)
        return value
    except kernel.Invalid:
        return None


def command_status(program):
    """Check a closed source computation before seeing any linked bytes."""
    ops = program.ops
    try:
        result, _ = Expansion(program).result(program.functions["main"], {})
        proposed = ops.simplify(result)
        if not ops.is_int_value(proposed):
            raise kernel.Unsupported("expected a closed integer expression")
        value = proposed.as_long()
        if not 0 <= value <= program.bounds["usize"][1]:
            raise kernel.Unsupported("expected a machine-sized result")
        # Independently check the *whole* value on the original equation.
        # The linker gets only the program. Its exit need match only a byte.
        if ops is replay_terms:
            nodes = replay_terms.encode([result == value])
        else:
            from . import integer_terms
            nodes, _ = integer_terms.encode([result == value])
        kernel.evaluate(nodes, [])
        return value % 256
    except kernel.Invalid as exc:
        from .codeproof import fail
        fail("code_result", "cannot determine the exit byte from the checked Slop body. "
             "Add an ensures clause that fixes the exit status.", function="main", detail=str(exc))


def counted(proof):
    proof.count += 1
    if not proof.spec.program.replaying:
        proof.integer_refutations += 1


def plan(proof, fn):
    # An equation settles the result, but says nothing about a writable slice.
    if equation(fn) is not None and not proof.outputs:
        return "definition", None
    if unique(proof, fn):
        counted(proof)
        return "unique_contract", None
    result = None if proof.outputs else direct(proof, fn)
    if result is None:
        from .codeproof import fail
        claim = f"cannot prove that the contract of {fn.name}"
        if not proof.outputs:
            fail("code_result", f"{claim} allows only one result. "
                 "Add a postcondition that determines the result for each input.", function=fn.name)
        names, both = [*proof.outputs], "the result and " if fn.result != "Unit" else ""
        fail("code_result", f"{claim} settles {both}every byte of {' and '.join(names)}. Say what each byte holds in "
             f"the end, as in all(0,{names[0]}.len,|i| {names[0]}[i]==...), with the plain index on the left. "
             f"Try ./slop check FILE --library {fn.name} --outcomes to see what is still open.", function=fn.name)
    return "body", result
