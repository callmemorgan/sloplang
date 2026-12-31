"""Bind an executable's observable results to an already proved Slop unit."""

from dataclasses import dataclass, replace
from itertools import combinations, product
from functools import cached_property
import re

from . import instances, replay_terms
from .contracts import Check, Function, Products, Program, Rejected, Slice, shown, values
from .focus_proof import Failure
from .induction import loops


OPTIONS = {"random_seed": 0, "rlimit": 1_000_000}
SHORT = (500_000, 500_000, 1_000_000, 1_000_000)  # steps for each attempt at a question about ranges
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


def output_slice(ty, mode):
    """A byte slice that the function can also write to."""
    return (ty, mode) == ("u8", "exclusive_slice")


def linked_slice(ty, mode):
    return byte_slice(ty, mode) or output_slice(ty, mode)


def local_computation(program, fn, *, wasm=False):
    """Allow internal mutation only behind a closed or scalar-by-value boundary."""
    # A caller supplies no writable storage except whole byte slices in
    # WebAssembly. Any other mut parameter on a helper refers to a local
    # value, and the source checker verifies each loan.
    # The linked code must still pass the same instruction and effect checks.
    scalar = {*program.bounds, "Bool"}
    slices = [name for name, ty, mode in fn.params if wasm and linked_slice(ty, mode)]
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
                or not wasm and current.body.uses_arrays(skip_assert_literals=True)):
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


def recursive_meaning(program, fn):
    """A function that calls itself and gives a contract or an invariant behind this function its meaning."""
    todo, seen = [fn.symbol], set()
    while todo:
        if (symbol := todo.pop()) in program.definitions:
            return program.functions[symbol].name
        if symbol not in seen:
            seen.add(symbol)
            todo += [*program.runtime_calls[symbol], *(site.text for site in program.equations.sites[symbol])]
    return None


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
    writes = wasm and any(output_slice(ty, mode) for _, ty, mode in fn.params)
    if not local_computation(program, fn, wasm=wasm) or fn.result not in scalar and not (writes and fn.result == "Unit"):
        needs = ("scalar values or byte slices, no external effects and no recursion" if wasm else
                 "scalar values, no external effects and no loops")
        fail("code_export", f"{name} needs {needs}")
    if (words := sum(1+linked_slice(ty, mode) for _, ty, mode in fn.params)) > 32:
        fail("code_export", f"{name} takes {words} machine words of arguments. The limit is 32, and a slice takes two")
    if counts_bytes(program, fn):
        fail("code_export", f"the contract of {name} counts bytes, which the instruction checker cannot do yet")
    if used := recursive_meaning(program, fn):
        fail("code_export", f"a contract or an invariant behind {name} uses {used}, which calls itself. The instruction "
             "checker cannot follow that yet")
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
            params.extend([32, 32] if linked_slice(ty, mode) else [max(32, self.width(ty))])
        return tuple(params), () if fn.result == "Unit" else (max(32, self.width(fn.result)),)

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
    from . import contracts
    info = {"solver": contracts.settings(spec.program.ops, **OPTIONS)}
    if integer_refutations:
        info["integer_refutations"] = integer_refutations
    return info


def finish_paths(proof, cases):
    """Prove coverage and verify each possible return under its own guard.

    A case without a result is a trap. Its own obligation already shows
    that valid input never gets there. WebAssembly adds the final memory.
    """
    ops = proof.ops
    if not proof.trial and all(result is None for _, result, *_ in cases):
        # No input can be both allowed and inside memory. A useful module never does this.
        fail("code_mismatch", f"{proof.name} stops on every input", function=proof.name)
    if len(cases) == 1 and ops.is_true(cases[0][0]):
        proof.finish(*cases[0][1:])
        return
    proof.require(ops.Or(*(guard for guard, *_ in cases)), "can fail to return")
    for guard, result, *memory in cases:
        if result is not None and not ops.is_false(ops.simplify(guard)):
            proof.finish(result, *memory, guard=guard)


def refuted(context, query, limits):
    """Ask about one question several times, with a new solver for each attempt.

    A question about ranges can take 50 times as long with one seed as with
    another. So a few short attempts settle more than a single long one.
    """
    import z3
    for seed, limit in enumerate(limits):
        solver = z3.Solver(ctx=context)
        solver.set(random_seed=seed, rlimit=limit)
        solver.add(*query)
        if (outcome := solver.check()) != z3.unknown:
            break
    return outcome, solver


class Obligation:
    """Any raw ABI input for each parameter. No caller promise can narrow this domain.

    A byte slice names a range of one memory whose size and contents are
    also arbitrary. The code has to stop, and may only stop, when a range
    reaches past the end of memory or a writable one overlaps another.
    Two readable slices may overlap. Every write stays inside a writable
    slice, so no other byte ever changes.

    A caller who breaks a precondition loses the promises about the result,
    and the call may stop. Everything else holds for that caller too.
    """
    trial = False
    recorder = None  # A list that gets each loop of the main pass, for a proof that needs no search.
    loop = None  # Only a trial follows a single loop.
    unrolled = False  # Whether the compiler wrote out an inner loop.
    extends = False  # Whether 32 bits stand for a longer register that repeats their sign, as on RISC-V.

    def __init__(self, spec, name, pages=(1, PAGE)):
        from . import linked_memory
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
        self.split_paths = self.product_guards or any(linked_slice(ty, mode) for _, ty, mode in params)
        self.retried = 0
        self.integer_refutations = 0
        self.products = None if spec.program.replaying else Products(self.ops)
        self.result_check = None
        self.expected = None
        self.memory = self.ops.Array("machine_memory", self.ops.IntSort(), self.ops.IntSort())
        self.start = linked_memory.Unknown(self.ops, self.memory)
        self.unknown = [self.memory]  # and what it holds at the start of an iteration
        self.regions = []
        self.readable = []   # the ranges that only the caller can write to
        self.outputs = {}    # the name of each writable slice, with its range
        self.tested = {}     # what the first tests on a path say about the slices
        self.learned = {}    # facts about loops, with the tests on the way there
        self.split = {}      # and the separate tests of each path
        self.simpler = {}    # each of those without the wraps that never happen
        self.terms = None if spec.program.replaying else instances.Terms(self.ops)
        self.bytes = {}      # where the domain says that a cell holds a byte
        self.reads = set()   # positions of the instructions that read memory
        self.writes = set()
        self.loops = set()   # and of the loops that can repeat
        self.entered = []    # the loops so far, in order, for running a later one on small inputs
        self.suggestions = {}  # guesses about a loop inside another, by position
        self.arbitrary_words = self.arbitrary_memories = 0
        self.passed = []     # loops that a search has settled, each with those in its body
        self.planned = []    # those in a body that the checker has yet to reach
        self.indexes = []    # where the source is in each loop so far
        abi = iter(enumerate(self.params))
        for param, ty, mode in params:
            if linked_slice(ty, mode):
                start, length = (self.ops.Int(f"machine_arg_{i}") for i, _ in (next(abi), next(abi)))
                self.parts.extend(((start, 32), (length, 32)))
                raw.extend((start, length))
                region = start, length  # Later code compares these by identity, so keep one object.
                self.regions.append(region)
                if output_slice(ty, mode):
                    self.outputs[param] = region
                else:
                    self.readable.append(region)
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
            self.fits = self.ops.And(*(start+length <= PAGE*self.pages for start, length in self.regions))
            self.valid = self.ops.And(*self.fits.args if self.spec.program.replaying else self.fits.children(),
                                      *(self.apart(a, b) for a, b in product(self.outputs.values(), self.readable)),
                                      *(self.apart(a, b) for a, b in combinations(self.outputs.values(), 2)))
        self.domain = [self.ops.And(0 <= arg, arg < 1 << bits) for arg, bits in self.parts] + limits
        self.arguments = tuple(self.domain)
        self.recipes = {}      # what was enough for each loop when an earlier path entered it
        self.reused = False    # whether another path relied on one of those
        self.skipped = False   # whether the search for loop facts passed over a local that no iteration reads
        self.thorough = False  # and whether to try those as well
        self.samples = []  # states that short runs of the loops got to
        self.pool = None   # and all of those that can show that a claim is wrong
        self.factors = {}  # bounds on the factors of a product, from the facts about it
        self.lemmas = {}   # small questions about remainders, and whether each has a proof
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

    def apart(self, left, right):
        """Two ranges share no byte. An empty one shares none with anything."""
        (a, n), (b, m) = left, right
        return self.ops.Or(n == 0, m == 0, a+n <= b, b+m <= a)

    @cached_property
    def depth(self):
        """How many loops of the source run inside each other at most."""
        from . import loop_nests
        fn = self.spec.exports.get(self.name)
        return 0 if fn is None or self.outputs else loop_nests.depth(self.spec.program, fn.symbol)

    def pieces(self, claim):
        """The claims to prove one at a time. Those about ranges inside other ranges are hard enough by themselves."""
        from . import address_ranges, machine_words
        if self.depth < 2:
            return claim,
        parts = machine_words.conjuncts(self.ops, claim)
        return [piece for part in parts for piece in address_ranges.columns(self.ops, part)] if self.unrolled else parts

    def kept(self, claim):
        """A claim that only a caller who keeps the preconditions can rely on."""
        return claim if self.promised is None else self.ops.Implies(self.promised, claim)

    def contract(self, fn):
        """Evaluate the clauses of a function about linked memory."""
        from .address_ranges import Addresses
        check = Check(self.spec.program, fn)
        if self.regions:
            check.ops = Addresses(self.ops, spelled=self.unrolled)
        return check

    def simplify(self, term):
        from . import machine_words
        return machine_words.simplify(self.ops, term, self.parts, self.signed_parts)

    def arbitrary(self, bits):
        """A machine word with no known value, such as a local at the top of a loop."""
        word = self.ops.Int(f"machine_word_{self.arbitrary_words}")
        self.arbitrary_words += 1
        self.add(bits, word)
        return word

    def add(self, bits, word):
        self.parts.append((word, bits))
        self.domain.append(self.ops.And(0 <= word, word < 1 << bits))

    def unknown_memory(self):
        """Any contents of the writable slices, such as at the top of a loop that writes."""
        from . import linked_memory
        found = []
        for region in self.outputs.values():
            self.arbitrary_memories += 1
            name = f"machine_memory_{self.arbitrary_memories}"
            found.append((region, self.ops.Array(name, self.ops.IntSort(), self.ops.IntSort())))
        self.unknown.extend(array for _, array in found)
        return linked_memory.Unknown(self.ops, self.memory, tuple(found))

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
                question, = self.products.hide(z3.And(*domain, value != original))
                probe.add(question.translate(context))
                if probe.check() == z3.unsat:
                    return original
        return value

    def require(self, condition, message, near=(), /, **observed):
        """Prove a claim or report how it can fail. Without a solver, try the nearby facts about ranges first."""
        self.count += 1
        original = condition
        domain, ranges = self.assumed(condition)
        # A full-width input can be sign-extended, multiplied and
        # narrowed again. Both proof paths can drop redundant casts.
        if self.simplify_words:
            from . import machine_words
            condition = machine_words.simplify(self.ops, condition, self.parts, self.signed_parts)
        if self.spec.program.replaying:
            from . import linked_integer
            linked_integer.require(self, domain, ranges, condition, message, observed, original, near)
            return
        import z3
        if self.outputs and z3.is_implies(original) and self.implied(*original.children(), self.ranges):
            return  # That leaves out how the slices lie, which hardly ever matters.

        # Integer bounds can rule out a bad product without nonlinear
        # solver search. Only a separately checked refutation suffices.
        if self.product_guards:
            from . import linked_integer
            if linked_integer.refuted(domain, condition):
                self.integer_refutations += 1
                return

        # The ABI domain bounds each input part. Remove only redundant
        # truncations to that width, including ones exposed by a move.
        query, = self.products.hide(z3.And(*domain, z3.Not(condition)))
        identities = [(x % (1 << bits), x) for x, bits in self.parts]
        if identities:
            for _ in range(4):
                reduced = z3.simplify(z3.substitute(query, *identities))
                if reduced.eq(query):
                    break
                query = reduced
        # Isolate the solver from allocation order in earlier functions.
        context = z3.Context()
        plain = query.translate(context)
        outcome, solver = refuted(context, [plain], (OPTIONS["rlimit"],))
        if outcome != z3.unsat and self.regions and ranges:
            goal, = self.products.hide(z3.Not(condition))
            if instances.impossible(z3, self.products.hide(*domain, *ranges, self.every_byte()), goal,
                                    3*OPTIONS["rlimit"], terms=self.terms, context=context):
                return
        # Most claims need only the bounds above. Add ranges if they do not
        # settle it. A contract can also read cells that the code never loads.
        # Usually a single range is enough, and the others only slow Z3 down.
        for some, limits in (*(([fact], SHORT[:1]) for fact in ranges if len(ranges) > 1), (ranges, SHORT),
                             ([*ranges, self.every_byte()], SHORT)) if self.regions else ():
            if outcome == z3.unsat:
                break
            extra = [part.translate(context) for part in self.products.hide(*some)]
            outcome, solver = refuted(context, [plain, *extra], limits)
        shorten = outcome == z3.sat and self.regions
        model = solver.model() if outcome == z3.sat else None
        if outcome == z3.unknown and self.ranges and self.indexes:
            from .address_ranges import instance, outermost
            # Facts that arrive one by one can lead the solver astray. Start over with all of them.
            # A claim about all rows also holds for this one, but the solver may not think of it.
            here = [z3.Implies(claim, instance(z3, claim, i)) for claim in outermost(z3, condition) for i in self.indexes]
            if self.entails(z3.BoolVal(True), condition, [*self.ranges, *here]):
                return
        if outcome == z3.unknown and not self.regions:
            from . import linked_integer
            # The code behind a division by a constant is hard for the solver, though linear bounds settle it.
            if linked_integer.refuted(domain, condition, products=False):
                self.integer_refutations += 1
                return
        if outcome == z3.unknown:
            from . import contracts, second_tries
            # Keep every product abstraction and every range of the final try.
            limit = contracts.OPTIONS["rlimit"]
            facts = [plain, *extra] if self.regions else [plain]
            outcome, model, steps, reason = second_tries.ask(facts, "ALL", limit, second_tries.FUNCTION*limit-self.retried)
            self.retried += steps
            if outcome == z3.unknown:
                fail("code_unknown", f"could not decide the code proof for {self.name}", function=self.name, detail=reason)
        if outcome != z3.unsat:
            for limit in (0, 1, 2, 4, 8) if shorten else ():
                # A short slice is easier to read. The claim has already failed.
                small = z3.And(*(length <= limit for _, length in self.regions))
                if solver.check(small.translate(context)) == z3.sat:
                    model = solver.model()
                    break
            model = model.translate(query.ctx)
            facts = (*self.domain, *self.ranges, z3.Not(original))
            if (not self.products.confirm(model, facts) or
                    original is not condition and not self.breaks(model, original)):
                fail("code_unknown", "could not confirm the original instruction witness", function=self.name)
            self.mismatch(model, message, observed)

    def every_byte(self):
        """Each address holds a byte, whatever the host wrote there."""
        cell = self.ops.Int("cell")
        return self.ops.And(*(self.ops.ForAll(cell, self.ops.And(0 <= memory[cell], memory[cell] <= 255))
                              for memory in self.unknown))

    def breaks(self, model, claim):
        """Confirm that an assignment violates a claim as it stood before any rewriting."""
        import z3

        if z3.is_false(model.eval(claim, model_completion=True)):
            return True
        # Evaluation leaves a quantifier as it is. Fix every input and ask again.
        terms = [part for part, _ in self.parts] + (self.unknown if self.regions else [])
        solver = z3.Solver()
        solver.set(**OPTIONS)
        solver.add(*self.domain, *self.ranges, *(term == model.eval(term, model_completion=True) for term in terms), z3.Not(claim))
        return solver.check() == z3.sat

    def mismatch(self, model, message, observed):
        """Report inputs for which the linked code breaks a requirement."""
        found = {"function": self.name, "inputs": values(model, self.inputs),
                 "outcome": {name: self.contents(model, value) if isinstance(value, Slice) else values(model, value)
                             for name, value in observed.items()}}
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
            fail("code_loop", f"cannot prove every iteration of {self.name}. It {doubt}", witness="induction", **shown(found))
        fail("code_mismatch", f"{self.name} {message}", witness="executable", **shown(found))

    def contents(self, model, part):
        """The bytes of a writable slice at some point, given one input."""
        size = values(model, part.length)
        if size > 128:
            return {"len": size, "symbolic": True}
        cells = [values(model, part.data[part.start+i]) for i in range(size)]
        return {"len": size, "default": 0, "items": [[i, n] for i, n in enumerate(cells) if n]}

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

    def conditions(self, guard):
        """What a path has tested so far, in order. That the slices are valid stays one test once the path knows it."""
        from .address_ranges import operands
        key = guard.get_id() if hasattr(guard, "get_id") else id(guard)
        if key not in self.split:
            found, todo = {}, [guard]
            while todo:
                term = todo.pop()
                op, args = operands(self.ops, term)
                if op == "and" and not term.eq(self.valid):
                    todo.extend(reversed(args))
                elif not self.ops.is_true(term):
                    found.setdefault(term.get_id() if hasattr(term, "get_id") else id(term), term)
            self.split[key] = guard, tuple(found.values())  # Keeping the guard keeps its key.
        return self.split[key][1]

    def learn(self, guard, fact, *, ranged=False):
        """Note a proved fact that holds on one path and on every path that continues it."""
        entry = self.ops.Implies(self.simplify(guard), fact)
        # A search inside another loop has to pass its guarded facts back
        # to the outer loop, whose path can join several of those branches.
        if not self.entered or self.outputs:
            self.learned[id(entry)] = entry, self.keys(guard), fact
        (self.ranges if ranged else self.domain).append(entry)

    def keys(self, guard):
        return {test.get_id() if hasattr(test, "get_id") else id(test) for test in self.conditions(guard)}

    def given(self, facts, guard, *, all_=True):
        """The same facts, but without the tests that this path has already passed.

        That is only the second half of an implication whose first half is
        assumed anyway. A question with more tests to compare takes much
        longer. Facts about another path can stay out of a mere guess.
        """
        keys = self.keys(guard)
        for entry in facts:
            _, needed, fact = self.learned.get(id(entry), (None, None, None))
            if needed is None or needed <= keys:
                yield entry if needed is None else fact
            elif all_:
                yield entry

    def assumed(self, condition):
        """What to assume while proving a condition, first the plain facts and then those about ranges."""
        from .address_ranges import operands
        op, args = operands(self.ops, condition)
        guard = args[0] if op == "=>" else self.ops.BoolVal(True)
        return [*self.given(self.domain, guard)], [*self.given(self.ranges, guard)]

    def plain(self, test):
        """One test of a path without the wraps that never happen. Later questions ask about the same tests."""
        key = test.get_id() if hasattr(test, "get_id") else id(test)
        if key not in self.simpler:
            self.simpler[key] = test, test if test.eq(self.valid) else self.simplify(test)
        return self.simpler[key][1]

    def either(self, left, right):
        """Two paths meet. Name what both have tested only once, since facts about loops depend on it."""
        ops = self.ops
        if ops.is_false(left) or ops.is_false(right):
            return right if ops.is_false(left) else left
        a, b = self.conditions(left), self.conditions(right)
        both = self.keys(left) & self.keys(right)
        if not both:
            return ops.Or(left, right)

        def split(tests):
            keys = [test.get_id() if hasattr(test, "get_id") else id(test) for test in tests]
            return ([test for key, test in zip(keys, tests) if key in both], [test for key, test in zip(keys, tests) if key not in both])

        (common, a), (_, b) = split(a), split(b)
        if not a or not b or len(a) == len(b) == 1 and (a[0].eq(ops.Not(b[0])) or b[0].eq(ops.Not(a[0]))):
            return ops.And(*common)
        return ops.And(*common, ops.Or(ops.And(*a), ops.And(*b)))

    def apart_from(self, guard, other):
        """The tests of a path that another path has not passed."""
        both = self.keys(guard) & self.keys(other)
        return self.ops.And(*(test for test in self.conditions(guard) if not self.keys(test) <= both)) if both else guard

    def imagine(self, guard=None, words=()):
        """Add states to look at before a proof, with some that get to this point if the caller names it."""
        from . import loop_samples
        if self.pool is None:
            self.pool = loop_samples.Pool(self.ops)
        self.pool.states.extend(loop_samples.imagined(self, guard, words))

    def implied(self, guard, claim, ranges=(), *, quick=False):
        """Try to settle a useful fact about one path. Failure costs nothing but time."""
        ops = self.ops
        if self.pool is None:
            self.imagine()
        claim = self.simplify(claim)
        tests = [self.plain(test) for test in self.conditions(guard)]
        domain, ranges = [*self.given(self.domain, guard, all_=False)], [*self.given(ranges, guard, all_=False)]
        if self.pool.refutes([*tests, *domain, *ranges], claim):
            return False
        if self.outputs:
            # Once each access has its slice, nothing else depends on how
            # the slices lie relative to each other. Those are many cases.
            tests = [self.fits if test.eq(self.valid) else test for test in tests]
        guard = ops.And(*tests)
        if self.spec.program.replaying:
            from . import linked_integer
            # Each byte of a wide store adds a case. Questions about addresses alone are short or hopeless.
            work = 200_000 if quick else 1_000_000 if not ranges else 8_000_000 if self.outputs else 2_000_000
            return linked_integer.implied(self, domain, guard, claim, ranges, work)
        import z3
        context = z3.Context()

        def ruled_out(*some):
            goal, = self.products.hide(ops.Not(claim))
            return instances.impossible(z3, self.products.hide(*domain, guard, *some), goal,
                                        100_000 if quick else 3*OPTIONS["rlimit"], terms=self.terms, context=context)

        if self.product_guards:
            # Start without the exact value of a product, since Z3 has no reliable limit there.
            if ruled_out(*ranges):
                return True
            if quick:
                return False
        probe = z3.Solver(ctx=context)
        probe.set(random_seed=0, rlimit=20_000 if quick else 200_000)
        question, = self.products.hide(z3.And(*domain, guard, ops.Not(claim)))
        probe.add(question.translate(context))
        outcome = probe.check()
        if outcome == z3.unsat or self.product_guards:
            return outcome == z3.unsat
        # Sums of choices in the tests of a path can use up those steps.
        if not ranges:
            return outcome == z3.unknown and not quick and ruled_out()
        if ruled_out(*ranges):
            return True
        if quick:
            return False
        # Some claims need a range at two places.
        query = question.translate(context), self.products.hide(z3.And(*ranges))[0].translate(context)
        return refuted(context, query, SHORT)[0] == z3.unsat

    def entails(self, guard, claim, ranges):
        """Like implied, but with more time and all the ranges from the start."""
        ops = self.ops
        if self.spec.program.replaying:
            from . import linked_integer
            return linked_integer.entailed(self, guard, claim, ranges)
        import z3
        context = z3.Context()
        probe = z3.Solver(ctx=context)
        probe.set(random_seed=0, rlimit=1_000_000)
        question, = self.products.hide(z3.And(*self.domain, *ranges, guard, ops.Not(claim)))
        probe.add(question.translate(context))
        return probe.check() == z3.unsat

    def unwrapped(self, word, guard, otherwise):
        """The sum behind a 32-bit word, if it stays in range on this path."""
        from . import machine_words
        total = machine_words.unwrapped(self.ops, self.simplify(word), 32)
        if total is not None:
            centred = machine_words.recentred(self.ops, total, 32)
            for sum_ in (centred,) if centred.eq(total) else (centred, total):
                if self.implied(guard, self.ops.And(0 <= sum_, sum_ < 1 << 32)):
                    return sum_
        return otherwise

    def flags(self, both, x, y, guard):
        """Join two locals that hold 0 or 1 on this path, as in a nested loop that remembers what it found."""
        ops = self.ops
        if self.depth > 1:
            from .loop_nests import flag, small
            if self.implied(guard, small(ops, x, y)):
                return flag(ops, both, x, y)
        return None

    def chosen(self, word, guard):
        """The side of a select that this path always takes, if there is one."""
        from . import machine_words
        while (parts := machine_words.choice(self.ops, word)) is not None:
            test, yes, no = parts
            if self.implied(guard, test):
                word = yes
            elif self.implied(guard, self.ops.Not(test)):
                word = no
            else:
                break
        return word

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

    def address(self, word, offset, guard):
        address = self.exact(word, guard)
        # The sum is exact. An address past 4 GiB traps, never wraps.
        return address+offset if offset else address

    def allowed(self, guard):
        """Whether the code is known to have refused every call that it has to refuse."""
        return any(test.eq(self.valid) for test in self.conditions(guard))

    def restated(self, guard):
        """Say what the first tests on a path mean, instead of how they work.

        They refuse a slice that leaves memory or overlaps another. That takes
        long sums and flags, and all that follows depends on the answer. Both
        directions have to hold, since guards also tell paths apart.
        """
        from .address_ranges import operands
        if not self.outputs or self.allowed(guard):
            return guard
        ops, tests = self.ops, self.conditions(guard)
        left, found, others = list(operands(ops, self.valid)[1]), [], []
        for size, test in enumerate(tests, 1):
            key = tuple(part.get_id() if hasattr(part, "get_id") else id(part) for part in tests[:size])
            if key not in self.tested:
                # Usually one test settles one of the rules. Keep these terms
                # alive, since the key only names them.
                about = self.unknowns(test)
                self.tested[key] = tests[:size], next(
                    (rule for rule in left if self.unknowns(rule) == about and self.same([*found, *others], test, rule)), None)
            if (rule := self.tested[key][1]) is None:
                others.append(test)
                continue
            found.append(rule)
            left = [other for other in left if other is not rule]
            if not left:
                return ops.And(self.valid, *others, *tests[size:])
        return guard

    def unknowns(self, test):
        """The names in a test. Two tests about different ones rarely say the same, so nobody tries to prove it."""
        from . import loop_samples
        from .address_ranges import visit
        return {loop_samples.name(self.ops, part) for part in visit(self.ops, test)
                if (part.op in ("Int", "Bool") if self.spec.program.replaying else
                    self.ops.is_const(part) and part.decl().kind() == self.ops.Z3_OP_UNINTERPRETED)}

    def admitted(self, guard):
        """Settle that the slices are fine before the search for facts about a loop.

        Every guess would fail otherwise, and each of those takes a while.
        """
        from .address_ranges import operands
        if not self.outputs or self.allowed(guard):
            return guard
        self.require(self.ops.Implies(guard, self.valid), "can enter a loop with a slice outside memory or an overlap")
        # The tests that led here often say the same in a longer way.
        rules = operands(self.ops, self.valid)[1]
        return self.ops.And(self.valid, *(
            test for test in self.conditions(guard)
            if not any(self.unknowns(test) <= self.unknowns(rule) and self.implied(rule, test, quick=True) for rule in rules)))

    def same(self, known, left, right):
        """Whether two claims agree on every input that meets some others."""
        agree = all(self.implied(self.ops.And(*known, a), b) for a, b in ((left, right), (right, left)))
        self.count += 2*agree
        return agree

    def inside(self, address, size, regions, guard):
        """These bytes belong to a single argument, and the call was allowed."""
        ops = self.ops
        inside = [ops.And(start <= address, address+size <= start+length) for start, length in regions]
        if ops.is_expr(size):
            # A copy or fill of nothing still stops if it begins past the end of memory.
            inside.append(ops.And(size == 0, address <= PAGE*self.pages))
        return ops.Or(*inside) if self.allowed(guard) else ops.And(self.valid, ops.Or(*inside))

    def load(self, word, offset, size, guard, memory):
        """Read little-endian bytes that belong to a single argument.

        The rule covers every read, even one whose result goes unused.
        """
        address = self.address(word, offset, guard)
        self.require(self.ops.Implies(guard, self.inside(address, size, self.regions, guard)),
                     "can read outside its arguments", address=address, bytes=self.ops.IntVal(size))
        return self.word(address, size, guard, memory)

    def region(self, address, size, guard, regions):
        """The one slice that holds these bytes, if the path settles that."""
        if guard is not None:
            for region in regions:
                if self.implied(guard, self.inside(address, size, [region], guard)):
                    return region
        return None

    def source(self, address, size, guard, memory):
        """Where to look for these bytes, as a memory and a region.

        Writes stay inside the writable slices, and those overlap no other
        slice. So a byte of a readable one is still what the caller wrote.
        """
        if not self.outputs or memory is self.start:
            return self.start, None
        for region in self.readable:
            if self.region(address, size, guard, [region]):
                return self.start, region
        return memory, self.region(address, size, guard, self.outputs.values())

    def word(self, address, size, guard, memory):
        from . import linked_memory
        ops = self.ops
        memory, region = self.source(address, size, guard, memory)
        while isinstance(memory, linked_memory.Stored) and (
                gap := linked_memory.distance(ops, address, memory.address)) is not None:
            if gap == 0 and size == len(memory.bytes):
                return self.simplify(memory.word % (1 << 8*size))
            if -size < gap < len(memory.bytes):
                break
            memory = memory.before
        word = None
        for i in range(size):
            query = linked_memory.Query(ops, region, guard is not None and (
                lambda claim: self.implied(guard, claim, quick=True)))
            byte = query.byte(memory, linked_memory.further(ops, address, i))
            # Each address in the model holds a byte, whatever the host or an
            # earlier iteration wrote. Say so only about unknown contents. A
            # stored byte can have been simplified for its own path.
            for cell in query.cells:
                key = cell.get_id() if hasattr(cell, "get_id") else tuple(replay_terms.encode_value(cell))
                at, fact = self.bytes.get(key, (0, None))
                # A search can take back what it added.
                if fact is None or at >= len(self.domain) or self.domain[at] is not fact:
                    self.bytes[key] = len(self.domain), ops.And(0 <= cell, cell <= 255)
                    self.domain.append(self.bytes[key][1])
            word = byte if word is None else word + byte*(1 << 8*i)
        return word

    def target(self, address, size, guard):
        """The writable slice that a write belongs to, or None for any of them."""
        first, *others = self.outputs.values()
        return self.region(address, size, guard, self.outputs.values()) if others else first

    def store(self, word, offset, size, value, guard, memory):
        """Write little-endian bytes that belong to a single writable argument."""
        address = self.address(word, offset, guard)
        self.require(self.ops.Implies(guard, self.inside(address, size, self.outputs.values(), guard)),
                     "can write outside its writable arguments", address=address, bytes=self.ops.IntVal(size))
        return self.stored(address, size, value, guard, memory)

    def stored(self, address, size, value, guard, memory):
        from . import linked_memory
        return linked_memory.Stored(memory, self.target(address, size, guard), address, value,
                                    linked_memory.split(self, value, size))

    def fill(self, start, length, value, guard, memory):
        """Set every byte of a range to the low byte of a word."""
        start, length = self.exact(start, guard), self.exact(length, guard)
        self.require(self.ops.Implies(guard, self.inside(start, length, self.outputs.values(), guard)),
                     "can write outside its writable arguments", address=start, bytes=length)
        return self.filled(start, length, value, guard, memory)

    def filled(self, start, length, value, guard, memory):
        from . import linked_memory
        byte = self.simplify(value % 256)
        return linked_memory.Filled(memory, self.target(start, length, guard), start, length, lambda address: byte)

    def move(self, target, source, length, guard, memory):
        """Copy a range as if through a buffer, since the two can overlap."""
        target, source, length = (self.exact(word, guard) for word in (target, source, length))
        self.require(self.ops.Implies(guard, self.inside(source, length, self.regions, guard)),
                     "can read outside its arguments", address=source, bytes=length)
        self.require(self.ops.Implies(guard, self.inside(target, length, self.outputs.values(), guard)),
                     "can write outside its writable arguments", address=target, bytes=length)
        return self.moved(target, source, length, guard, memory)

    def moved(self, target, source, length, guard, memory):
        from . import linked_memory
        before = linked_memory.View(*self.source(source, length, guard, memory))
        return linked_memory.Filled(memory, self.target(target, length, guard), target, length,
                                    lambda address: before[source+(address-target)])

    def afresh(self, settled, *pages):
        """The same proof, but with a full search for the facts about each loop.

        What was settled before the first attempt still holds and still counts.
        """
        again = type(self)(self.spec, self.name, *pages)
        again.result_check, again.expected, again.thorough = self.result_check, self.expected, True
        again.count, again.integer_refutations = settled
        return again

    def patiently(self, check):
        """Check a native function. Returns the report and the proof that it comes from.

        What was enough for a loop on one path can be true but too little on
        another, so a proof that relied on that gets a second attempt.
        """
        settled = self.count, self.integer_refutations
        try:
            return check(self), self
        except Failure:
            if not self.reused:
                raise
        proof = self.afresh(settled)
        return check(proof), proof

    def settle(self):
        """A weak postcondition can admit two different implementations.

        Justify equality once by the contract, or compare on every path.
        """
        if self.result_check is None:
            from . import exact_result
            self.result_check, self.expected = exact_result.plan(self, self.spec.exports[self.name])

    def finish(self, result, memory=None, *, guard=None):
        def check_return(claim, message, **outcome):
            self.require(claim if guard is None else self.ops.Implies(guard, claim), message, **outcome)

        if self.name == "_start":
            check_return(result == self.spec.status, f"can exit with a status other than {self.spec.status}",
                         status=result)
            return
        fn = self.spec.exports[self.name]
        if self.regions:
            check_return(self.valid, "can return for a slice outside memory" + " or an overlap"*bool(self.outputs))
        # In a promise a writable slice means its final contents.
        after = {name: replace(self.inputs[name], data=memory.within(region)) for name, region in self.outputs.items()}
        if fn.result != "Unit":
            if self.split_paths and guard is not None:
                result = self.exact(result, guard)
                if self.depth > 1:
                    result = self.chosen(result, guard)
            from . import machine_words
            flag = machine_words.predicate_bit(self.ops, result) if fn.result == "Bool" else None
            out = self.spec.decode(result, fn.result) if flag is None else flag
            if self.split_paths:
                out = self.simplify(out)
            # Narrow returns must be properly extended to the ABI width. In
            # particular a true predicate promises the integer 1, never 2.
            canonical = self.ops.If(out, 1, 0) if fn.result == "Bool" else out % (1 << self.results[0])
            check_return(result == canonical, "can return a noncanonical value", raw=result)
            after["out"] = out
        check = self.contract(fn)
        for clause in fn.post:
            promise = check.predicate(clause, {**self.inputs, **after}, self.inputs)
            for part in self.pieces(promise):
                check_return(self.kept(part), "can violate its Slop postcondition", **after)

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
                       parameter_types=["mut [u8]" if output_slice(ty, mode) else "[u8]" if byte_slice(ty, mode) else ty
                                        for _, ty, mode in fn.params],
                       result_type=fn.result, result_check=self.result_check)
            if fn.pre:
                row["precondition"] = True
            if self.regions:
                row["reads"] = len(self.reads)
            if self.outputs:
                row["writes"] = len(self.writes)
            if self.loops:
                row["loops"] = len(self.loops)
        return row
