"""Bind an executable's observable results to an already proved Slop unit."""

from dataclasses import dataclass
import re

if __package__:
    from .contracts import Check, Function, Program, Rejected, values
    from .focus_proof import Failure
    from .induction import loops
else:
    from contracts import Check, Function, Program, Rejected, values
    from focus_proof import Failure
    from induction import loops


OPTIONS = {"random_seed": 0, "rlimit": 1_000_000}
MAX_EXPORTS = 64


def fail(code, message, **extra):
    raise Failure(code, message, fields={"category": "proof", "code": code, "message": message, **extra})


def local_computation(program, fn):
    """Allow internal mutation only behind a closed or scalar-by-value boundary."""
    # No caller supplies writable storage. A mut parameter on a helper
    # refers to a local value, and the source checker verifies each loan.
    # The linked code must still pass the same instruction and effect checks.
    scalar = {*program.bounds, "Bool"}
    if any(mode != "values" or ty not in scalar for _, ty, mode in fn.params):
        return False
    todo = [fn.symbol]
    seen = set()
    while todo:
        symbol = todo.pop()
        if symbol in seen:
            continue
        seen.add(symbol)
        current = program.functions[symbol]
        if (set(current.effects) - {"state"} or current.stdin or symbol in program.recursive or
                symbol in program.static.sites or current.body.uses_arrays(skip_assert_literals=True)
                or any(loops(current.body)) or program.output.used[symbol]):
            return False
        todo.extend(program.runtime_calls[current.symbol])
    return True


def closed_command(program):
    entry = program.functions["main"]
    return not entry.params and local_computation(program, entry)


def exit_status(program):
    """The low byte fixed by the entry contract alone, if unique."""
    if not closed_command(program):
        return None
    entry = program.functions["main"]
    if entry.result == "Unit":
        return 0
    check = Check(program, entry)
    out = check.fresh("usize", entry.node)
    for clause in entry.post:
        check.add(check.predicate(clause, {"out": out}, {}))
    if program.replaying:
        from . import certified_exit
        return certified_exit.status(check.facts, out, program.bounds["usize"][1])
    example = check.model(program.ops.BoolVal(True), entry.node)
    if example is None:
        fail("code_contract", "no exit status meets the proved entry contract")
    status = values(example, out) % 256
    if check.model(out % 256 != status, entry.node) is not None:
        return None
    return status


def check_export_name(name):
    if not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]*", name) or name in ("memory", "main"):
        fail("code_export", f"invalid or reserved export name {name!r}")


def export(program, name, *, local=False):
    check_export_name(name)
    matches = [fn for fn in program.functions.values() if fn.public and not fn.template and
               fn.name == name and (not local or fn.file == 0)]
    if len(matches) != 1:
        fail("code_export", f"expected one public, non-generic function named {name}")
    fn = matches[0]
    scalar = {*program.bounds, "Bool"}
    if fn.pre or not local_computation(program, fn) or fn.result not in scalar or len(fn.params) > 32:
        fail("code_export", f"{name} needs scalar values, no external effects, no loops and no preconditions")
    if not re.fullmatch(r"[0-9]+_[A-Za-z0-9_]+", fn.symbol):
        fail("code_export", f"invalid compiler symbol for {name}")
    return fn


@dataclass(frozen=True)
class Profile:
    program: Program
    status: int | None
    exports: dict[str, Function]
    exit_check: str | None = None

    @property
    def library(self):
        return self.status is None

    def width(self, ty):
        if ty == "Bool":
            return 1
        low, high = self.program.bounds[ty]
        return (high-low).bit_length()

    def signature(self, name):
        if name == "_start":
            return (), ()
        fn = self.exports[name]
        params = tuple(max(32, self.width(ty)) for _, ty, _ in fn.params)
        return params, (max(32, self.width(fn.result)),)

    def decode(self, raw, ty):
        if ty == "Bool":
            return raw != 0
        modulus = 1 << self.width(ty)
        n = raw % modulus
        return self.program.ops.If(n < modulus//2, n, n-modulus) if ty.startswith("i") else n


def library_profile(program, names):
    if not names or len(names) != len(set(names)) or len(names) > MAX_EXPORTS:
        fail("code_export", f"choose between one and {MAX_EXPORTS} distinct export names")
    return Profile(program, None, {name: export(program, name, local=True) for name in names})


def profile(program, names=(), *, required=False):
    if len(names) != len(set(names)) or len(names) > MAX_EXPORTS:
        fail("code_export", f"choose up to {MAX_EXPORTS} distinct export names")
    try:
        status = exit_status(program)
        method = "unit" if program.functions["main"].result == "Unit" else "unique_contract"
        if status is None and closed_command(program):
            # Two permitted exit bytes say nothing about which one this
            # particular body returns. Do not use the compiled code to pick.
            from . import exact_result
            status = exact_result.command_status(program)
            method = "body"
    except Rejected as exc:
        raise Failure(exc.diagnostic["code"], str(exc), fields=exc.diagnostic) from exc
    if status is None:
        if required or names:
            fail("code_profile", "a code proof needs a loop-free command with no external effects")
        return None
    return Profile(program, status, {name: export(program, name) for name in names}, method)


def engine(spec, integer_refutations=0):
    if spec.program.replaying:
        return {"checker": "integer_kernel"}
    info = {"solver": {"z3": spec.program.ops.get_version_string(), **OPTIONS}}
    if integer_refutations:
        info["integer_refutations"] = integer_refutations
    return info


def finish_paths(proof, cases):
    """Prove coverage and verify each possible return under its own guard."""
    ops = proof.ops
    if len(cases) == 1 and ops.is_true(cases[0][0]):
        proof.finish(cases[0][1])
        return
    proof.require(ops.Or(*(guard for guard, _ in cases)), "can fail to return")
    for guard, result in cases:
        if not ops.is_false(ops.simplify(guard)):
            proof.finish(result, guard=guard)


class Obligation:
    """One raw ABI input per parameter. No caller promise can narrow this domain."""
    def __init__(self, spec, name):
        self.ops = spec.program.ops
        self.spec = spec
        self.name = name
        self.params, self.results = spec.signature(name)
        # A narrow argument still occupies a full ABI word. Split it into
        # independent low and high parts so that ordinary low-byte reads
        # are easy to prove. Keep both parts in every instruction input.
        self.parts = []
        self.signed_parts = []
        self.inputs = {}
        raw = []
        fn = spec.exports.get(name)
        params = () if fn is None else fn.params
        # In nonlinear formulas the unsplit words keep variable divisors
        # identical to the arguments recognized by operand().
        split = fn is not None and not fn.node.has_variable_divisor(spec.program.bounds)
        # Keep variable divisors intact for the solver, including both
        # appearances of d in the signed remainder n - trunc_div(n,d)*d.
        self.simplify_words = split or spec.program.replaying
        self.product_guards = split and fn.node.nonlinear()
        self.integer_refutations = 0
        self.result_check = None
        self.expected = None
        for i, ((param, ty, _), bits) in enumerate(zip(params, self.params, strict=True)):
            width = spec.width(ty) if split and ty != "Bool" else bits
            word = self.ops.Int(f"machine_arg_{i}")
            self.parts.append((word, width))
            if self.product_guards and ty.startswith("i"):
                self.signed_parts.append((word, width))
            if width < bits:
                high = self.ops.Int(f"machine_high_{i}")
                self.parts.append((high, bits-width))
                word += high * (1 << width)
            raw.append(word)
            self.inputs[param] = spec.decode(word, ty)
        self.raw = tuple(raw)
        self.domain = [self.ops.And(0 <= arg, arg < 1 << bits) for arg, bits in self.parts]
        self.count = 0

    def operand(self, value, *, path=None, magnitudes=False):
        if self.spec.program.replaying:
            from . import linked_integer
            return linked_integer.operand(self, value, path, magnitudes=magnitudes)
        import z3

        # Sign extension, truncation and moves often preserve an argument.
        # Prove equality on all inputs reaching the instruction. Keep
        # the original expression if the equality cannot be decided.
        if not z3.is_int_value(value):
            domain = self.domain if path is None else [*self.domain, path]
            inputs = list(self.inputs.values())
            if magnitudes:
                inputs.extend(-x for x in self.inputs.values() if z3.is_int(x))
            for original in inputs:
                if not z3.is_int(original):
                    continue
                if original.eq(value):
                    return original
                context = z3.Context()
                probe = z3.Solver(ctx=context)
                probe.set(random_seed=0, rlimit=20_000)
                probe.add(z3.And(*domain, value != original).translate(context))
                if probe.check() == z3.unsat:
                    return original
        return value

    def require(self, condition, message, **observed):
        self.count += 1
        original = condition
        # A full-width input can be sign-extended, multiplied and
        # narrowed again. Both proof paths can drop redundant casts.
        if self.simplify_words:
            from . import machine_words
            condition = machine_words.simplify(self.ops, condition, self.parts, self.signed_parts)
        if self.spec.program.replaying:
            from . import linked_integer
            linked_integer.require(self, condition, message, observed, original)
            return
        import z3

        # Integer bounds can rule out a bad product without nonlinear
        # solver search. Only a separately checked refutation suffices.
        if self.product_guards:
            from . import linked_integer
            if linked_integer.refuted_product(self.domain, condition):
                self.integer_refutations += 1
                return

        # The ABI domain bounds each input part. Remove only redundant
        # truncations to that width, including ones exposed by a move.
        query = z3.And(*self.domain, z3.Not(condition))
        identities = [(x % (1 << bits), x) for x, bits in self.parts]
        if identities:
            for _ in range(4):
                reduced = z3.simplify(z3.substitute(query, *identities))
                if reduced.eq(query):
                    break
                query = reduced
        # Isolate the solver from allocation order in earlier functions.
        context = z3.Context()
        solver = z3.Solver(ctx=context)
        solver.set(**OPTIONS)
        solver.add(query.translate(context))
        outcome = solver.check()
        if outcome == z3.unknown:
            fail("code_unknown", f"could not decide the code proof for {self.name}",
                 function=self.name, detail=solver.reason_unknown())
        if outcome != z3.unsat:
            model = solver.model().translate(query.ctx)
            if original is not condition and not z3.is_false(model.eval(original, model_completion=True)):
                fail("code_unknown", "could not confirm the original instruction witness", function=self.name)
            fail("code_mismatch", f"{self.name} {message}", function=self.name, witness="executable",
                 inputs=values(model, self.inputs), abi_inputs=[values(model, arg) for arg in self.raw],
                 outcome=values(model, observed))

    def finish(self, result, *, guard=None):
        def check_return(claim, message, **outcome):
            self.require(claim if guard is None else self.ops.Implies(guard, claim), message, **outcome)

        if self.name == "_start":
            check_return(result == self.spec.status, f"can exit with a status other than {self.spec.status}",
                         status=result)
            return
        fn = self.spec.exports[self.name]
        out = self.spec.decode(result, fn.result)
        # Narrow returns must be properly extended to the ABI width. In
        # particular a true predicate promises the integer 1, never 2.
        canonical = self.ops.If(out, 1, 0) if fn.result == "Bool" else out % (1 << self.results[0])
        check_return(result == canonical, "can return a noncanonical value", raw=result)
        check = Check(self.spec.program, fn)
        for clause in fn.post:
            promise = check.predicate(clause, {**self.inputs, "out": out}, self.inputs)
            check_return(promise, "can violate its Slop postcondition", out=out)

        # A weak postcondition can admit two different implementations.
        # Justify equality once by the contract, or compare on every path.
        if self.result_check is None:
            from . import exact_result
            self.result_check, self.expected = exact_result.plan(self, fn)
        if self.expected is not None:
            check_return(out == self.expected, "returns a different value from the checked Slop source",
                         out=out, source=self.expected)

    def report(self):
        row = {"name": self.name, "parameters": list(self.params), "results": list(self.results),
               "obligations": self.count}
        if self.name != "_start":
            fn = self.spec.exports[self.name]
            row.update(file=self.spec.program.paths[fn.file], parameter_types=[ty for _, ty, _ in fn.params],
                       result_type=fn.result, result_check=self.result_check)
        return row
