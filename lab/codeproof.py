"""Bind an executable's observable results to an already proved Slop unit."""

from dataclasses import dataclass
import re

if __package__:
    from .contracts import Check, Function, Program, Rejected, Slice, values
    from .focus_proof import Failure
    from .induction import loops
else:
    from contracts import Check, Function, Program, Rejected, Slice, values
    from focus_proof import Failure
    from induction import loops


OPTIONS = {"random_seed": 0, "rlimit": 1_000_000}
MAX_EXPORTS = 64
PAGE = 65536  # bytes in a WebAssembly page, and the most pages a memory can have


def fail(code, message, **extra):
    raise Failure(code, message, fields={"category": "proof", "code": code, "message": message, **extra})


def walk(node):
    yield node
    for child in node.args:
        yield from walk(child)


def byte_slice(ty, mode):
    """Either spelling of a byte slice that the function can only read."""
    return (ty, mode) in (("u8", "borrowed"), ("Bytes", "values"))


def local_computation(program, fn, *, wasm=False):
    """Allow internal mutation only behind a closed or scalar-by-value boundary."""
    # No caller supplies writable storage. A mut parameter on a helper
    # refers to a local value, and the source checker verifies each loan.
    # The linked code must still pass the same instruction and effect checks.
    scalar = {*program.bounds, "Bool"}
    slices = [name for name, ty, mode in fn.params if wasm and byte_slice(ty, mode)]
    if any((mode != "values" or ty not in scalar) and name not in slices for name, ty, mode in fn.params):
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
                symbol in program.static.sites or program.output.used[symbol] or not wasm and any(loops(current.body))
                or not slices and current.body.uses_arrays(skip_assert_literals=True)):
            return False
        todo.extend(program.runtime_calls[current.symbol])
    return True


def counts_bytes(program, fn):
    """Does this contract use count_byte, perhaps through a function that it mentions?"""
    todo, seen = [fn.symbol], set()
    while todo:
        if (symbol := todo.pop()) not in seen:
            seen.add(symbol)
            current = program.functions[symbol]
            names = {node.text for clause in (*current.pre, *current.post) for node in walk(clause)}
            if "count_byte" in names:
                return True
            todo.extend(names & program.functions.keys())
    return False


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


def export(program, name, *, local=False, wasm=False):
    check_export_name(name)
    matches = [fn for fn in program.functions.values() if fn.public and not fn.template and
               fn.name == name and (not local or fn.file == 0)]
    if len(matches) != 1:
        fail("code_export", f"expected one public, non-generic function named {name}")
    fn = matches[0]
    scalar = {*program.bounds, "Bool"}
    if fn.pre and not wasm:
        fail("code_export", f"{name} has a precondition, but nothing makes an outside caller respect it. "
             "In a native library, export a function that accepts any arguments")
    if not local_computation(program, fn, wasm=wasm) or fn.result not in scalar:
        needs = ("scalar values or read-only byte slices, no external effects and no recursion" if wasm else
                 "scalar values, no external effects and no loops")
        fail("code_export", f"{name} needs {needs}")
    if (words := sum(1+byte_slice(ty, mode) for _, ty, mode in fn.params)) > 32:
        fail("code_export", f"{name} takes {words} machine words of arguments. The limit is 32, and a slice takes two")
    if counts_bytes(program, fn):
        fail("code_export", f"the contract of {name} counts bytes, which the instruction checker cannot do yet")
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
        params = []
        for _, ty, mode in fn.params:
            # A slice travels as its address and its length in bytes.
            params.extend([32, 32] if byte_slice(ty, mode) else [max(32, self.width(ty))])
        return tuple(params), (max(32, self.width(fn.result)),)

    def decode(self, raw, ty):
        if ty == "Bool":
            return raw != 0
        modulus = 1 << self.width(ty)
        n = raw % modulus
        return self.program.ops.If(n < modulus//2, n, n-modulus) if ty.startswith("i") else n


def library_profile(program, names, *, wasm=False):
    if not names or len(names) != len(set(names)) or len(names) > MAX_EXPORTS:
        fail("code_export", f"choose between one and {MAX_EXPORTS} distinct export names")
    return Profile(program, None, {name: export(program, name, local=True, wasm=wasm) for name in names})


def profile(program, names=(), *, required=False, wasm=False):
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
    return Profile(program, status, {name: export(program, name, wasm=wasm) for name in names}, method)


def undecided(program):
    """The errors that leave a question open, then those from code that nests too deeply for Python."""
    if program.replaying:
        from .integer_kernel import Invalid
        return (Invalid,), (RecursionError,)
    # Z3's calls turn the second kind into an error about an argument.
    from ctypes import ArgumentError
    return (program.ops.Z3Exception,), (RecursionError, ArgumentError)


def engine(spec, integer_refutations=0):
    if spec.program.replaying:
        return {"checker": "integer_kernel"}
    info = {"solver": {"z3": spec.program.ops.get_version_string(), **OPTIONS}}
    if integer_refutations:
        info["integer_refutations"] = integer_refutations
    return info


def finish_paths(proof, cases):
    """Prove coverage and verify each possible return under its own guard.

    A case without a result is a trap. Its own obligation already shows
    that valid input never gets there.
    """
    ops = proof.ops
    if not proof.trial and all(result is None for _, result in cases):
        # No input can be both allowed and inside memory. A useful module never does this.
        fail("code_mismatch", f"{proof.name} stops on every input", function=proof.name)
    if len(cases) == 1 and ops.is_true(cases[0][0]):
        proof.finish(cases[0][1])
        return
    proof.require(ops.Or(*(guard for guard, _ in cases)), "can fail to return")
    for guard, result in cases:
        if result is not None and not ops.is_false(ops.simplify(guard)):
            proof.finish(result, guard=guard)


class Obligation:
    """Any raw ABI input for each parameter. No caller promise can narrow this domain.

    A byte slice names a range of one memory whose size and contents are
    also arbitrary. Slices may overlap, since nothing in these profiles
    can write to memory. The code has to stop, and may only stop, when a
    range reaches past the end of memory.

    A caller who breaks a precondition loses the promises about the result,
    and the call may stop. Everything else holds for that caller too.
    """
    trial = False
    loop = None  # Only a trial follows a single loop.

    def __init__(self, spec, name, pages=(1, PAGE)):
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
        self.split_paths = self.product_guards or any(byte_slice(ty, mode) for _, ty, mode in params)
        self.integer_refutations = 0
        self.result_check = None
        self.expected = None
        self.memory = self.ops.Array("machine_memory", self.ops.IntSort(), self.ops.IntSort())
        self.regions = []
        self.reads = set()   # positions of the instructions that read memory
        self.loops = set()   # and of the loops that can repeat
        self.arbitrary_words = 0
        abi = iter(enumerate(self.params))
        for param, ty, mode in params:
            if byte_slice(ty, mode):
                start, length = (self.ops.Int(f"machine_arg_{i}") for i, _ in (next(abi), next(abi)))
                self.parts.extend(((start, 32), (length, 32)))
                raw.extend((start, length))
                self.regions.append((start, length))
                self.inputs[param] = Slice("u8", self.memory, start, length, [])
                continue
            i, bits = next(abi)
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
        self.valid = self.ops.BoolVal(True)
        limits = []
        if self.regions:
            # The host can grow the memory between calls, up to the declared maximum or 4 GiB.
            self.pages = self.ops.Int("machine_pages")
            self.parts.append((self.pages, PAGE.bit_length()))
            limits.append(self.ops.And(pages[0] <= self.pages, self.pages <= pages[1]))
            self.valid = self.ops.And(*(start+length <= PAGE*self.pages for start, length in self.regions))
        self.domain = [self.ops.And(0 <= arg, arg < 1 << bits) for arg, bits in self.parts] + limits
        self.arguments = tuple(self.domain)
        self.ranges = []  # loop facts that use all(...), kept apart because they cost the most
        self.count = 0
        if self.split_paths:
            # A quantified claim keeps its terms as written, so start clean.
            self.inputs = {name: value if isinstance(value, Slice) else self.simplify(value)
                           for name, value in self.inputs.items()}
        self.promised = None
        if fn is not None and fn.pre:
            check = self.contract(fn)
            self.promised = self.ops.And(*(check.predicate(clause, self.inputs) for clause in fn.pre))

    def kept(self, claim):
        """A claim that only a caller who keeps the preconditions can rely on."""
        return claim if self.promised is None else self.ops.Implies(self.promised, claim)

    def contract(self, fn):
        """Evaluate the clauses of a function about linked memory."""
        from .address_ranges import Addresses
        check = Check(self.spec.program, fn)
        if self.regions:
            check.ops = Addresses(self.ops)
        return check

    def simplify(self, term):
        from . import machine_words
        return machine_words.simplify(self.ops, term, self.parts, self.signed_parts)

    def arbitrary(self, bits):
        """A machine word with no known value, such as a local at the top of a loop."""
        word = self.ops.Int(f"machine_word_{self.arbitrary_words}")
        self.arbitrary_words += 1
        self.parts.append((word, bits))
        self.domain.append(self.ops.And(0 <= word, word < 1 << bits))
        return word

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
        # Most claims need only the bounds above. Add ranges if they do not
        # settle it. A contract can also read cells that the code never loads.
        for fact in (z3.And(*self.ranges), self.every_byte()) if self.regions else ():
            if outcome == z3.unsat:
                break
            solver.add(fact.translate(context))
            outcome = solver.check()
        if outcome == z3.unknown:
            fail("code_unknown", f"could not decide the code proof for {self.name}",
                 function=self.name, detail=solver.reason_unknown())
        if outcome != z3.unsat:
            model = solver.model()
            for limit in (0, 1, 2, 4, 8) if self.regions else ():
                # A short slice is easier to read. The claim has already failed.
                small = z3.And(*(length <= limit for _, length in self.regions))
                if solver.check(small.translate(context)) == z3.sat:
                    model = solver.model()
                    break
            model = model.translate(query.ctx)
            if original is not condition and not self.breaks(model, original):
                fail("code_unknown", "could not confirm the original instruction witness", function=self.name)
            self.mismatch(model, message, observed)

    def every_byte(self):
        """Each address holds a byte, whatever the host wrote there."""
        cell = self.ops.Int("cell")
        return self.ops.ForAll(cell, self.ops.And(0 <= self.memory[cell], self.memory[cell] <= 255))

    def breaks(self, model, claim):
        """Confirm that an assignment violates a claim as it stood before any rewriting."""
        import z3

        if z3.is_false(model.eval(claim, model_completion=True)):
            return True
        # Evaluation leaves a quantifier as it is. Fix every input and ask again.
        terms = [part for part, _ in self.parts] + ([self.memory] if self.regions else [])
        solver = z3.Solver()
        solver.set(**OPTIONS)
        solver.add(*self.domain, *self.ranges, *(term == model.eval(term, model_completion=True) for term in terms), z3.Not(claim))
        return solver.check() == z3.sat

    def mismatch(self, model, message, observed):
        """Report inputs for which the linked code breaks a requirement."""
        found = {"function": self.name, "inputs": values(model, self.inputs), "outcome": values(model, observed)}
        if not self.loops:
            found["abi_inputs"] = [values(model, arg) for arg in self.raw]
            if self.regions:
                found["memory_pages"] = values(model, self.pages)
        # This comes last because it can use up the work that a model may do.
        if self.broken(model):
            found["breaks_precondition"] = True
        if self.loops:
            # The state at the top of a loop may be one that never occurs.
            doubt = message.replace("returns ", "can return ", 1).replace("can ", "might ", 1)
            fail("code_loop", f"cannot prove every iteration of {self.name}. It {doubt}", witness="induction", **found)
        fail("code_mismatch", f"{self.name} {message}", witness="executable", **found)

    def broken(self, model):
        """Whether these inputs are known to break a precondition. The code fails for them either way."""
        if self.promised is None:
            return False
        if not self.spec.program.replaying:
            return self.breaks(model, self.promised)
        try:
            return self.ops.is_false(model.eval(self.promised))
        except ValueError:  # This promise takes too much work to evaluate.
            return False

    def stop(self, guard):
        """A trap may refuse a slice that reaches past the end of memory, or a broken precondition."""
        if self.regions:
            self.require(self.ops.Implies(guard, self.kept(self.ops.Not(self.valid))), "can stop on valid input")
        else:
            self.require(self.kept(self.ops.Not(guard)), "can reach a WebAssembly trap")

    def implied(self, guard, claim, ranges=(), *, quick=False):
        """Try to settle a useful fact about one path. Failure costs nothing but time."""
        ops = self.ops
        if self.spec.program.replaying:
            from . import linked_integer
            return linked_integer.implied(self, guard, claim, ranges, 200_000 if quick else 2_000_000)
        import z3
        context = z3.Context()
        probe = z3.Solver(ctx=context)
        probe.set(random_seed=0, rlimit=20_000 if quick else 200_000)
        probe.add(z3.And(*self.domain, guard, ops.Not(claim)).translate(context))
        if probe.check() == z3.unsat:
            return True
        if not ranges:
            return False
        # A range takes more steps to use than a plain fact.
        probe.set(rlimit=1_000_000)
        probe.add(z3.And(*ranges).translate(context))
        return probe.check() == z3.unsat

    def unwrapped(self, word, guard, otherwise):
        """The sum behind a 32-bit word, if it stays in range on this path."""
        from . import machine_words
        total = machine_words.unwrapped(self.ops, self.simplify(word), 32)
        if total is not None and self.implied(guard, self.ops.And(0 <= total, total < 1 << 32)):
            return total
        return otherwise

    def exact(self, word, guard):
        return self.unwrapped(word, guard, self.simplify(word))

    def amount(self, word, bits, guard):
        """The part of a shift amount that counts, without a wrap if it stays in range on this path."""
        from . import machine_words
        word = self.simplify(word)
        choices = [word]
        if (total := machine_words.unwrapped(self.ops, word, 32)) is not None:
            # Subtracting 9 adds 2^32-9 in the instructions.
            choices = [total, total-(1 << 32), word]
        for choice in choices:
            if self.implied(guard, self.ops.And(0 <= choice, choice < bits), quick=True):
                return self.simplify(choice)
        return word % bits

    def load(self, address, offset, size, guard):
        """Read little-endian bytes that belong to a single argument.

        The rule covers every read, even one whose result goes unused.
        """
        ops = self.ops
        address = self.exact(address, guard)
        if offset:
            # The sum is exact. An address past 4 GiB traps, never wraps.
            address += offset
        inside = ops.Or(*(ops.And(start <= address, address+size <= start+length)
                          for start, length in self.regions))
        self.require(ops.Implies(guard, ops.And(self.valid, inside)), "can read outside its arguments",
                     address=address, bytes=ops.IntVal(size))
        return self.word(address, size)

    def word(self, address, size):
        ops = self.ops
        word = None
        for i in range(size):
            byte = self.memory[address+i if i else address]
            # Each address in the model holds a byte, whatever the host wrote.
            self.domain.append(ops.And(0 <= byte, byte <= 255))
            word = byte if word is None else word + byte*(1 << 8*i)
        return word

    def settle(self):
        """A weak postcondition can admit two different implementations.

        Justify equality once by the contract, or compare on every path.
        """
        if self.result_check is None:
            from . import exact_result
            self.result_check, self.expected = exact_result.plan(self, self.spec.exports[self.name])

    def finish(self, result, *, guard=None):
        def check_return(claim, message, **outcome):
            self.require(claim if guard is None else self.ops.Implies(guard, claim), message, **outcome)

        if self.name == "_start":
            check_return(result == self.spec.status, f"can exit with a status other than {self.spec.status}",
                         status=result)
            return
        fn = self.spec.exports[self.name]
        if self.regions:
            check_return(self.valid, "can return for a slice outside memory")
        if self.split_paths and guard is not None:
            result = self.exact(result, guard)
        out = self.spec.decode(result, fn.result)
        if self.split_paths:
            out = self.simplify(out)
        # Narrow returns must be properly extended to the ABI width. In
        # particular a true predicate promises the integer 1, never 2.
        canonical = self.ops.If(out, 1, 0) if fn.result == "Bool" else out % (1 << self.results[0])
        check_return(result == canonical, "can return a noncanonical value", raw=result)
        check = self.contract(fn)
        for clause in fn.post:
            promise = check.predicate(clause, {**self.inputs, "out": out}, self.inputs)
            check_return(self.kept(promise), "can violate its Slop postcondition", out=out)

        self.settle()
        if self.expected is not None:
            check_return(self.kept(out == self.expected), "returns a different value from the checked Slop source",
                         out=out, source=self.expected)

    def report(self):
        row = {"name": self.name, "parameters": list(self.params), "results": list(self.results),
               "obligations": self.count}
        if self.name != "_start":
            fn = self.spec.exports[self.name]
            row.update(file=self.spec.program.paths[fn.file],
                       parameter_types=["[u8]" if byte_slice(ty, mode) else ty for _, ty, mode in fn.params],
                       result_type=fn.result, result_check=self.result_check)
            if fn.pre:
                row["precondition"] = True
            if self.regions:
                row["reads"] = len(self.reads)
            if self.loops:
                row["loops"] = len(self.loops)
        return row
