"""Check linked WebAssembly against its source contract without any search.

A code certificate holds loop facts and proofs. All of it is untrusted. The
checker follows the instructions of each function once, asks its own questions
on the way and takes one proof from the certificate for each of them. A proof is
a list of steps, and the rules of the proof kernel check every one.

The kernel's rules are proved in Lean. What this file adds to them is not: the
meaning of the instructions, the questions, and three rules about proofs. A
proved lemma can serve as a fact, a claim about all indices can be shown for one
new index, and a part of a question can stand for anything at all.
"""

from dataclasses import dataclass, field, replace
from hashlib import sha256
from itertools import combinations, product
import operator

from . import address_ranges, bit_logic, codeproof, division_kernel, exact_result, integer_kernel as kernel, linked_memory, machine_words
from . import range_kernel, replay_terms as terms, slice_terms, wasm_binary
from .contracts import Rejected, Slice, truncating_division
from .proof_calls import equation
from .replay_terms import And, If, Implies, Int, IntVal, Not, Or, Term


FORMAT = "slop-wasm-code-1"
CHECKERS = "linked", "ranges"
MAX_FACTS = 4096
MAX_STEPS = 8192   # in one proof
LEAVES = {"Int": str, "Bool": str, "array": str, "int": int, "bool": bool}
RESULTS = {**dict.fromkeys(("and", "or", "not", "=>", "=", "!=", "<", ">", "<=", ">=", "forall"), "Bool"),
           **dict.fromkeys(("+", "-", "neg", "*", "div", "mod", "quot", "read", "select", "prefix"), "Int")}


class Invalid(ValueError):
    """This certificate does not prove what the checker asked."""


def named(term):
    """The free names in a term, each with its sort."""
    return {("Array" if op in ("read", "array") else op, args[0]) for op, *args in terms.encode_value(term)
            if op in ("Int", "Bool", "read", "array")}


def decode(nodes, scope):
    """Read a formula or a number that names only what is in scope."""
    if type(nodes) is not list or not 0 < len(nodes) <= kernel.MAX_NODES:
        raise Invalid("expected a bounded list of nodes")
    known = {}

    def visit(at, binders):
        if (at, binders) not in known:
            op, *args = nodes[at]
            if op == "bound":
                if type(args[0]) is not int or not 0 <= args[0] < len(binders):
                    raise Invalid("an index without its range")
                term = terms.Int(binders[args[0]])
            elif op in ("int", "bool"):
                term = (terms.IntVal if op == "int" else terms.BoolVal)(args[0])
            elif op in ("Int", "Bool"):
                term = Term(op, op, args[0])
            elif op == "read":
                term = Term("Int", "read", args[0], visit(args[1], binders))
            elif op == "forall":
                # No name in scope starts with this mark, and each nested range gets its own.
                name = f"$b{len(binders)}"
                term = terms.ForAll(terms.Int(name), visit(args[0], (name, *binders)))
            else:
                parts = [visit(i, binders) for i in args]
                term = Term(RESULTS.get(op) or parts[1].ty, op, *parts)
            known[at, binders] = term
        return known[at, binders]

    # Each child comes before its parent, so this ends.
    for at, node in enumerate(nodes):
        if type(node) is not list or not node or type(node[0]) is not str:
            raise Invalid("expected an operator and its arguments")
        op, *args = node
        if op in LEAVES or op == "bound":
            right = len(args) == 1 and type(args[0]) is LEAVES.get(op, int) and op != "array"
        elif op == "read":
            right = len(args) == 2 and type(args[0]) is str and type(args[1]) is int and 0 <= args[1] < at
        else:
            arity = {"not": 1, "neg": 1, "forall": 1, "if": 3}.get(op, 2)
            right = ((op in RESULTS or op == "if") and op not in ("select", "prefix") and (op in ("and", "or") or len(args) == arity)
                     and all(type(i) is int and 0 <= i < at for i in args))
        if not right:
            raise Invalid("malformed node in a formula")
    try:
        term = visit(len(nodes)-1, ())
        # Whatever reads the same way has just one spelling, and its sorts fit together.
        if [list(node) for node in terms.encode_value(term)] != nodes:
            raise Invalid("a formula is not in its shortest form")
        kernel.well_formed([*map(tuple, nodes), *([("=", len(nodes)-1, len(nodes)-1)] if term.ty == "Int" else [])])
    except (kernel.Invalid, RecursionError) as exc:
        raise Invalid(f"malformed formula. {exc}") from exc
    if not named(term) <= scope:
        raise Invalid("a formula names something that is not in scope")
    return term


def conjuncts(claims):
    return [part for claim in claims for part in machine_words.conjuncts(terms, claim)]


def sorts(nodes):
    """The sort of each node, and how many ranges around it a node still needs."""
    found, unbound = [], []
    for op, *args in nodes:
        if op == "bound":
            found.append("Int"), unbound.append(args[0]+1)
            continue
        if op in LEAVES:
            found.append({"int": "Int", "bool": "Bool"}.get(op, op)), unbound.append(0)
            continue
        parts = args[1:] if op == "read" else args
        found.append(RESULTS.get(op) or found[parts[1]])
        unbound.append(max([0, *(unbound[i] for i in parts)]) - (op == "forall"))
    return found, unbound


def question(facts, goal, free=()):
    """Ask whether the facts and the opposite of the goal can all be true. A free part can have any value of its sort."""
    nodes = terms.encode([*facts, Not(goal)])
    if free:
        found, unbound = sorts(nodes)
        names = {args[0] for op, *args in nodes if op in ("Int", "Bool")}
        last = -1
        for i in free:
            if type(i) is not int or not last < i < len(nodes)-1 or unbound[i] > 0 or found[i] not in ("Int", "Bool"):
                raise Invalid("expected parts of the question in order, none of them about the index of a range")
            if f"$f{i}" in names:
                raise Invalid("a new name is taken")
            nodes[i] = found[i], f"$f{i}"
            last = i
    return nodes


def refute(checker, nodes, evidence, budget):
    """Apply the rules of the proof kernel, as slop-verify does."""
    if checker == "ranges":
        range_kernel.check(nodes, evidence, budget, witness=False)
    elif checker == "linked":
        division_kernel.InstructionProblem(slice_terms.lower(nodes), budget).refute(evidence, budget)
    else:
        raise Invalid("unknown rules in a proof")


def opened(goal, scope, count=0):
    """What a claim assumes, what is left to show and the new names. A range is shown for one index that nothing is known about."""
    facts, names = [], []
    while True:
        if goal.op == "=>":
            facts += conjuncts([goal.args[0]])
            goal = goal.args[1]
        elif goal.op == "and" and len(goal.args) == 1:
            goal, = goal.args
        elif goal.op == "forall":
            name = f"$i{count+len(names)}"
            if ("Int", name) in scope or ("Int", name) in named(goal):
                raise Invalid("a new name is taken")
            names.append(name)
            goal = address_ranges.put(terms, goal.args[1], terms.Int(goal.args[0]), terms.Int(name))
        else:
            return facts, goal, names


def check_proof(proof, facts, goal, scope, asked=None):
    """Check that a claim follows from these facts. Every step but the last adds a lemma to them."""
    if type(proof) is not list or not 0 < len(proof) <= MAX_STEPS:
        raise Invalid("expected a proof")
    more, goal, names = opened(goal, scope)
    known, scope = [*conjuncts(facts), *more], scope | {("Int", name) for name in names}
    for at, step in enumerate(proof):
        last = at == len(proof)-1
        fields = {"checker", "use", "refutation"} | (set() if last else {"claim"})
        if type(step) is not dict or set(step) not in (fields, fields | {"free"}) or step["checker"] not in CHECKERS:
            raise Invalid("expected the rules, the facts and the refutation of a step")
        use, free = step["use"], step.get("free", ())
        if "free" in step and (type(free) is not list or not free) or type(use) is not list or any(type(i) is not int for i in use):
            raise Invalid("expected lists of numbers in a proof")
        claim = goal if last else decode(step["claim"], scope)
        if claim.ty != "Bool":
            raise Invalid("a lemma has to be true or false")
        local, target, _ = ([], goal, ()) if last else opened(claim, scope, len(names))
        have = [*known, *local]
        if any(not 0 <= i < len(have) for i in use) or any(a >= b for a, b in zip(use, use[1:])):
            raise Invalid("expected known facts in order")
        try:
            nodes = question([have[i] for i in use], target, free)
            if asked is not None:
                asked.append({"checker": step["checker"], "nodes": nodes, "refutation": step["refutation"]})
            refute(step["checker"], nodes, step["refutation"], kernel.Budget())
        except (kernel.Invalid, RecursionError) as exc:
            raise Invalid(f"a step does not check. {exc}") from exc
        known.append(claim)
        if len(known) > MAX_FACTS+MAX_STEPS:
            raise Invalid("too many facts")



# The meaning of the instructions. The operand stack carries unsigned mathematical integers.

PAGE = 65536
MEMORY = -1  # where a state keeps the memory, after all of its locals
MAX_LOCALS, MAX_INSTRUCTIONS, MAX_DEPTH, MAX_BRANCHES, MAX_PATHS, MAX_LOOPS = 256, 2048, 64, 128, 16, 64
TRUE, FALSE = terms.BoolVal(True), terms.BoolVal(False)
COMPARE = (operator.eq, operator.ne, operator.lt, operator.lt, operator.gt,
           operator.gt, operator.le, operator.le, operator.ge, operator.ge)
CONSTANTS = {0: operator.add, 1: operator.sub, 7: operator.and_, 8: operator.or_, 9: operator.xor}
# Result width, bytes read and sign extension for each load. Operand width and bytes written for each store.
LOADS = {0x28: (32, 4, False), 0x29: (64, 8, False),
         0x2c: (32, 1, True), 0x2d: (32, 1, False), 0x2e: (32, 2, True), 0x2f: (32, 2, False),
         0x30: (64, 1, True), 0x31: (64, 1, False), 0x32: (64, 2, True), 0x33: (64, 2, False),
         0x34: (64, 4, True), 0x35: (64, 4, False)}
STORES = {0x36: (32, 4), 0x37: (64, 8), 0x3a: (32, 1), 0x3b: (32, 2), 0x3c: (64, 1), 0x3d: (64, 2), 0x3e: (64, 4)}
# Instructions that take nothing from the bytes after them.
BARE = {0x00, 0x01, 0x05, 0x0f, 0x1a, 0x1b, 0x45, *range(0x46, 0x5b), *range(0x6a, 0x79), *range(0x7c, 0x8b),
        0xa7, 0xac, 0xad, *range(0xc0, 0xc5)}


def constant(term):
    return machine_words.constant(terms, term)


def is_false(term):
    return terms.is_false(term)


def signed(n, bits):
    return If(n < 1 << (bits-1), n, n - (1 << bits))


def shifted(op, x, k, bits):
    """Shift or rotate a word by a known amount. Any bits above its width are dropped later."""
    if k == 0:
        return x
    if op == 10:
        return x*(1 << k)
    if op == 11:
        return signed(x, bits) / (1 << k)
    if op == 12:
        return x / (1 << k)
    if op == 14:
        k = -k % bits  # Rotating right is the same as rotating left the rest of the way.
    return x % (1 << (bits-k))*(1 << k) + x / (1 << (bits-k))


def square(value):
    """A square is 0 or 1 modulo four, so its second bit is clear."""
    if value.op != "mod" or (n := constant(value.args[1])) is None or n < 4 or n % 4:
        return False
    term = value.args[0]
    return term.op == "*" and term.args[0].eq(term.args[1])


def written(code):
    """The locals and the memory that the loop starting here can change."""
    scan = wasm_binary.Reader(code.data)
    scan.pos = code.pos
    found, depth = set(), 1
    while depth:
        op = scan.byte()
        if op in (0x02, 0x03, 0x04):
            scan.byte()
            depth += 1
        elif op == 0x0b:
            depth -= 1
        elif op in (0x0c, 0x0d) or 0x20 <= op <= 0x22:
            index = scan.integer()
            if op in (0x21, 0x22):
                found.add(index)
        elif op == 0x3f:
            scan.byte()
        elif op in (0x41, 0x42):
            scan.integer(32 if op == 0x41 else 64, signed=True)
        elif op in LOADS or op in STORES:
            scan.integer(), scan.integer()
            if op in STORES:
                found.add(MEMORY)
        elif op == 0xfc:
            scan.take(bulk(scan)[1])
            found.add(MEMORY)
        elif op not in BARE:
            raise unsupported(op, scan)
    return found


def bulk(code):
    """A copy or fill of a whole range, with the number of memory indexes that follow."""
    op = code.integer()
    if op not in (10, 11):
        raise Invalid(f"unsupported opcode 0xfc {op} at body byte {code.pos-1}")
    return op == 10, 2 if op == 10 else 1


def unsupported(op, code):
    return Invalid(f"unsupported opcode 0x{op:02x} at body byte {code.pos-1}")


@dataclass
class Block:
    incoming: list = field(default_factory=list)
    otherwise: tuple | None = None


@dataclass
class Loop:
    """What every path back to the start of a loop has to keep. Without a measure there is no such path."""

    changed: set
    head: list
    facts: list = ()
    measure: Term | None = None
    otherwise = None


class Function:
    """Follow every path of one function and take a proof from the certificate for each question on the way.

    A caller may pass anything. The code has to stop, and may only stop, when a
    slice reaches past the end of memory or a writable one overlaps another. A
    caller who breaks a precondition can also be stopped, and loses the promises
    about the result. The rest holds for that caller too.
    """

    def __init__(self, spec, name, data, entry, *, asked=None):
        self.spec, self.name, self.data, self.asked = spec, name, data, asked
        self.fn = spec.exports[name]
        self.params, self.results = spec.signature(name)
        self.entry = entry
        self.proofs = iter(entry["proofs"])
        self.loops = iter(entry["loops"])
        self.parts, self.signed_parts, self.inputs, self.raw = [], [], {}, []
        self.regions, self.readable, self.outputs = [], [], {}
        self.memory = terms.Array("machine_memory", "Int", "Int")
        self.start = linked_memory.Unknown(terms, self.memory)
        self.unknown = []
        self.learned = []  # facts with the tests of the path where they hold
        self.cells = set()
        self.words = self.visits = 0
        self.simpler, self.split, self.tested = {}, {}, {}
        self.accept()

    # Questions and answers.

    def next(self, facts, goal, needed):
        return next(self.proofs, None)

    def ask(self, facts, goal, *, needed=True):
        """Take the next proof. Without one a mandatory claim fails, and an optional one stays unused."""
        proof = self.next(facts, goal, needed)
        if proof == 0 and type(proof) is int:
            if needed:
                raise Invalid(f"{self.name} has a claim without a proof")
            return False
        try:
            check_proof(proof, facts, goal, set().union(*map(self.names, facts), self.names(goal)), self.asked)
        except Invalid as exc:
            raise Invalid(f"{self.name} has a proof that does not check. {exc}") from exc
        return True

    def names(self, term):
        if (found := self.simpler.get(("names", id(term)))) is None:
            found = self.simpler["names", id(term)] = term, named(term)
        return found[1]

    def given(self, guard):
        """What is known on one path."""
        tests = [self.plain(test) for test in self.conditions(guard)]
        keys = self.keys(guard)
        known = [fact if needed <= keys else Implies(test, fact) for needed, test, fact in self.learned]
        return [*self.domain, *known, *tests]

    def require(self, guard, claim):
        for part in machine_words.conjuncts(terms, claim):
            self.ask(self.given(guard), self.simplify(part))

    def implied(self, guard, claim):
        return self.ask(self.given(guard), self.simplify(claim), needed=False)

    # Inputs.

    def accept(self):
        """An argument with fewer bits than its word splits in two, and both parts can be anything."""
        words = iter(enumerate(self.params))
        for param, ty, mode in self.fn.params:
            if codeproof.linked_slice(ty, mode):
                region = start, length = tuple(Int(f"machine_arg_{i}") for i, _ in (next(words), next(words)))
                self.parts += (start, 32), (length, 32)
                self.raw += region
                self.regions.append(region)
                if codeproof.output_slice(ty, mode):
                    self.outputs[param] = region
                else:
                    self.readable.append(region)
                self.inputs[param] = Slice("u8", self.memory, start, length, [])
                continue
            i, bits = next(words)
            width = self.spec.width(ty) if ty != "Bool" else bits
            word = Int(f"machine_arg_{i}")
            self.parts.append((word, width))
            if ty.startswith("i"):
                self.signed_parts.append((word, width))
            if width < bits:
                high = Int(f"machine_high_{i}")
                self.parts.append((high, bits-width))
                word += high * (1 << width)
            self.raw.append(word)
            self.inputs[param] = self.spec.decode(word, ty)
        self.valid = TRUE
        if self.regions:
            self.pages = Int("machine_pages")
            self.parts.append((self.pages, PAGE.bit_length()))
            self.fits = [start+length <= PAGE*self.pages for start, length in self.regions]
            apart = [*product(self.outputs.values(), self.readable), *combinations(self.outputs.values(), 2)]
            self.valid = And(*self.fits, *(self.apart(a, b) for a, b in apart))
        self.domain = [self.bounded(word, bits) for word, bits in self.parts]
        if self.regions:
            # Nothing here depends on the limits of this memory. The host can also grow it between calls.
            self.domain.append(self.pages <= PAGE)
        self.arguments = tuple(self.domain)
        if self.regions:
            self.holds_bytes(self.memory)
        self.simple_inputs()
        self.promised = None
        if self.fn.pre:
            check = self.contract()
            self.promised = And(*(check.predicate(clause, self.inputs) for clause in self.fn.pre))

    def simple_inputs(self):
        self.inputs = {name: value if isinstance(value, Slice) else self.simplify(value) for name, value in self.inputs.items()}

    @staticmethod
    def bounded(word, bits):
        return And(0 <= word, word < 1 << bits)

    @staticmethod
    def apart(left, right):
        """Two ranges share no byte. An empty one shares none with anything."""
        (a, n), (b, m) = left, right
        return Or(n == 0, m == 0, a+n <= b, b+m <= a)

    def holds_bytes(self, memory):
        """Each address holds a byte, whatever the host or an earlier iteration wrote there."""
        cell = Int("cell")
        self.unknown.append(memory)
        self.domain.append(terms.ForAll(cell, And(0 <= memory[cell], memory[cell] <= 255)))

    def contract(self):
        from .contracts import Check
        check = Check(self.spec.program, self.fn)
        if self.regions:
            check.ops = address_ranges.Addresses(terms)
        return check

    def kept(self, claim):
        """A claim that only a caller who keeps the preconditions can rely on."""
        return claim if self.promised is None else Implies(self.promised, claim)

    # Tests on a path.

    def simplify(self, term):
        return machine_words.simplify(terms, term, self.parts, self.signed_parts)

    def plain(self, test):
        """One test without the wraps that never happen. Whether the slices are fine stays one test."""
        if id(test) not in self.simpler:
            self.simpler[id(test)] = test, test if test.eq(self.valid) else self.simplify(test)
        return self.simpler[id(test)][1]

    def conditions(self, guard):
        """What a path has tested so far, in order."""
        if id(guard) not in self.split:
            found, todo = {}, [guard]
            while todo:
                term = todo.pop()
                if term.op == "and" and not term.eq(self.valid):
                    todo.extend(reversed(term.args))
                elif not terms.is_true(term):
                    found.setdefault(id(term), term)
            self.split[id(guard)] = guard, tuple(found.values())
        return self.split[id(guard)][1]

    def keys(self, guard):
        return {id(test) for test in self.conditions(guard)}

    def either(self, left, right):
        """Two paths meet. Name what both have tested only once."""
        if is_false(left) or is_false(right):
            return right if is_false(left) else left
        a, b = self.conditions(left), self.conditions(right)
        both = self.keys(left) & self.keys(right)
        if not both:
            return Or(left, right)
        common = [test for test in a if id(test) in both]
        a, b = ([test for test in tests if id(test) not in both] for tests in (a, b))
        if not a or not b or len(a) == len(b) == 1 and (a[0].eq(Not(b[0])) or b[0].eq(Not(a[0]))):
            return And(*common)
        return And(*common, Or(And(*a), And(*b)))

    def apart_from(self, guard, other):
        """The tests of a path that another path has not passed."""
        both = self.keys(guard) & self.keys(other)
        return And(*(test for test in self.conditions(guard) if id(test) not in both)) if both else guard

    def allowed(self, guard):
        return any(test.eq(self.valid) for test in self.conditions(guard))

    def restated(self, guard):
        """Say what the first tests of a path mean for the slices, with a proof in both directions."""
        if not self.outputs or self.allowed(guard):
            return guard
        tests = self.conditions(guard)
        left, found, others = list(self.valid.args), [], []
        for size, test in enumerate(tests, 1):
            key = tuple(id(part) for part in tests[:size])
            if key not in self.tested:
                about, known = {name for name in self.names(test)}, And(*found, *others)
                self.tested[key] = tests[:size], next((rule for rule in left if self.names(rule) == about and
                                                       self.implied(And(known, test), rule) and self.implied(And(known, rule), test)), None)
            if (rule := self.tested[key][1]) is None:
                others.append(test)
                continue
            found.append(rule)
            left = [other for other in left if other is not rule]
            if not left:
                return And(self.valid, *others, *tests[size:])
        return guard

    def admitted(self, guard):
        """Settle that the slices are fine before a loop."""
        if not self.outputs or self.allowed(guard):
            return guard
        self.require(guard, self.valid)
        return And(self.valid, guard)

    # Rewrites. Each one that takes a proof goes unused without it.

    def unwrapped(self, word, guard, otherwise):
        """The sum behind a 32-bit word, if it stays in range on this path."""
        total = machine_words.unwrapped(terms, self.simplify(word), 32)
        if total is not None:
            centred = machine_words.recentred(terms, total, 32)
            for sum_ in (centred,) if centred.eq(total) else (centred, total):
                if self.implied(guard, And(0 <= sum_, sum_ < 1 << 32)):
                    return sum_
        return otherwise

    def exact(self, word, guard):
        return self.unwrapped(word, guard, self.simplify(word))

    def amount(self, word, bits, guard):
        """The part of a shift amount that counts, without a wrap if it stays in range on this path."""
        word = self.simplify(word)
        choices = [word]
        if (total := machine_words.unwrapped(terms, word, 32)) is not None:
            choices = [total, total-(1 << 32), word]  # Subtracting 9 adds 2^32-9 in the instructions.
        for choice in choices:
            if self.implied(guard, And(0 <= choice, choice < bits)):
                return self.simplify(choice)
        return word % bits

    def operand(self, value, guard, *, negative=False):
        """An argument that this operand is equal to on every input that gets here."""
        if constant(value) is None:
            inputs = [x for x in self.inputs.values() if terms.is_int(x)]
            for original in (*inputs, *([-x for x in inputs] if negative else ())):
                if value.eq(original) or self.implied(guard, value == original):
                    return original
        return value

    def chosen(self, word, guard):
        """The side of a select that this path always takes, if there is one."""
        while word.op == "if":
            test, yes, no = word.args
            if self.implied(guard, test):
                word = yes
            elif self.implied(guard, Not(test)):
                word = no
            else:
                break
        return word

    # Memory.

    def inside(self, address, size, regions):
        """These bytes belong to a single argument, and the call was allowed."""
        found = [And(start <= address, address+size <= start+length) for start, length in regions]
        if terms.is_expr(size):
            found.append(And(size == 0, address <= PAGE*self.pages))  # Even nothing has to begin inside memory.
        return Or(*found)

    def access(self, guard, address, size, regions):
        if not self.allowed(guard):
            self.require(guard, self.valid)
        self.require(guard, self.inside(address, size, regions))

    def region(self, address, size, guard, regions):
        """The one slice that holds these bytes, if the path settles that."""
        return next((region for region in regions if self.implied(guard, self.inside(address, size, [region]))), None)

    def source(self, address, size, guard, memory):
        """Writes stay inside the writable slices, so a byte of a readable one is still what the caller wrote."""
        if not self.outputs or memory is self.start:
            return self.start, None
        for region in self.readable:
            if self.region(address, size, guard, [region]) is not None:
                return self.start, region
        return memory, self.target(address, size, guard)

    def target(self, address, size, guard):
        """The writable slice that holds these bytes, or None for any of them."""
        first, *others = self.outputs.values()
        return self.region(address, size, guard, self.outputs.values()) if others else first

    def address(self, word, offset, guard):
        address = self.exact(word, guard)
        return address+offset if offset else address  # An address past 4 GiB traps, never wraps.

    def load(self, word, offset, size, guard, memory):
        """Read little-endian bytes. Whichever write each of them meets, a proof can rule it out or in."""
        address = self.address(word, offset, guard)
        self.access(guard, address, size, self.regions)
        memory, region = self.source(address, size, guard, memory)
        while isinstance(memory, linked_memory.Stored) and (gap := linked_memory.distance(terms, address, memory.address)) is not None:
            if gap == 0 and size == len(memory.bytes):
                return self.simplify(memory.word % (1 << 8*size))
            if -size < gap < len(memory.bytes):
                break
            memory = memory.before
        word = None
        for i in range(size):
            query = linked_memory.Query(terms, region, lambda claim: self.implied(guard, claim))
            byte = query.byte(memory, linked_memory.further(terms, address, i))
            for cell in query.cells:
                if (key := tuple(terms.encode_value(cell))) not in self.cells:
                    self.cells.add(key)
                    self.domain.append(And(0 <= cell, cell <= 255))
            word = byte if word is None else word + byte*(1 << 8*i)
        return word

    def store(self, word, offset, size, value, guard, memory):
        address = self.address(word, offset, guard)
        self.access(guard, address, size, self.outputs.values())
        return linked_memory.Stored(memory, self.target(address, size, guard), address, value, linked_memory.split(self, value, size))

    ops = terms  # linked_memory.split asks for it.

    def fill(self, start, length, value, guard, memory):
        start, length = self.exact(start, guard), self.exact(length, guard)
        self.access(guard, start, length, self.outputs.values())
        byte = self.simplify(value % 256)
        return linked_memory.Filled(memory, self.target(start, length, guard), start, length, lambda address: byte)

    def move(self, target, source, length, guard, memory):
        """Copy a range as if through a buffer, since the two can overlap."""
        target, source, length = (self.exact(word, guard) for word in (target, source, length))
        self.access(guard, source, length, self.regions)
        self.access(guard, target, length, self.outputs.values())
        before = linked_memory.View(*self.source(source, length, guard, memory))
        return linked_memory.Filled(memory, self.target(target, length, guard), target, length,
                                    lambda address: before[source+(address-target)])

    # Loops.

    def resolve(self, claim, slots):
        """What a claim about any state says about this one."""
        histories = [slots[MEMORY][1].within(region) for region in self.outputs.values()]
        seen = {}

        def visit(term):
            if not isinstance(term, Term):
                return term
            if id(term) not in seen:
                if term.op == "Int" and term.args[0].startswith("local:"):
                    new = slots[int(term.args[0][6:])][1]
                else:
                    args = [visit(arg) for arg in term.args]
                    if term.op == "read" and args[0].startswith("memory:"):
                        new = histories[int(args[0][7:])][args[1]]
                    else:
                        new = term if all(a is b for a, b in zip(args, term.args)) else type(term)(term.ty, term.op, *args)
                seen[id(term)] = new
            return seen[id(term)]

        return visit(claim)

    def scope(self, slots):
        """What a claim about a loop may name. A word from one of its iterations would be another one next time."""
        return {*(("Int", word.args[0]) for word, _ in self.parts), *(("Array", memory.args[0]) for memory in self.unknown),
                *(("Int", f"local:{i}") for i in range(len(slots)-1)), *(("Array", f"memory:{i}") for i in range(len(self.outputs)))}

    def next_loop(self, live, slots, changed, code):
        return next(self.loops, False)

    def enter(self, live, slots, code, frames):
        """Show what holds at the start, forget everything that the loop changes and go on with an arbitrary iteration."""
        changed = written(code)
        if any(i >= len(slots)-1 for i in changed):
            raise Invalid("invalid local index")
        self.visits += 1
        row = self.next_loop(live, slots, changed, code)
        if row is None:
            return Loop(changed, slots.copy())
        if type(row) is not dict or set(row) != {"facts", "measure"} or type(row["facts"]) is not list or self.visits > MAX_LOOPS:
            raise Invalid("expected the facts and the measure of a loop")
        scope = self.scope(slots)
        facts, measure = [decode(nodes, scope) for nodes in row["facts"]], decode(row["measure"], scope)
        if any(fact.ty != "Bool" for fact in facts) or measure.ty != "Int":
            raise Invalid("a loop needs claims and a number that shrinks")
        for fact in facts:
            self.require(live, self.resolve(fact, slots))
        for i in sorted(changed-{MEMORY}):
            bits = slots[i][0]
            word = Int(f"machine_word_{self.words}")
            self.words += 1
            self.parts.append((word, bits))
            self.domain.append(self.bounded(word, bits))
            slots[i] = bits, word
        if MEMORY in changed:
            arrays = []
            for region in self.outputs.values():
                arrays.append((region, terms.Array(f"machine_memory_{len(self.unknown)}", "Int", "Int")))
                self.holds_bytes(arrays[-1][1])
            slots[MEMORY] = 0, linked_memory.Unknown(terms, self.memory, tuple(arrays))
        test, needed = self.simplify(live), self.keys(live)
        self.learned += [(needed, test, self.simplify(self.resolve(fact, slots))) for fact in facts]
        return Loop(changed, slots.copy(), facts, measure)

    def again(self, loop, guard, slots):
        """Every path back to the start keeps the facts and makes the number smaller. It never goes below zero."""
        if loop.measure is None:
            raise Invalid("unexpected branch back to the start of a loop")
        for fact in loop.facts:
            self.require(guard, self.resolve(fact, slots))
        before, after = self.resolve(loop.measure, loop.head), self.resolve(loop.measure, slots)
        self.require(guard, And(0 <= after, after < before))

    # Instructions.

    def merge(self, block, live, slots):
        if block.otherwise is not None:
            block.incoming.append(block.otherwise)
        for guard, saved in block.incoming:
            if is_false(guard):
                continue
            if is_false(live):
                slots[:], live = saved, guard  # Nothing falls through to here.
                continue
            chosen = self.apart_from(guard, live)
            live = self.either(live, guard)
            for i, (bits, prior) in enumerate(saved):
                value = slots[i][1]
                slots[i] = bits, value if prior is value or prior.eq(value) else linked_memory.merge(terms, chosen, prior, value)
        return live

    def binary(self, op, bits, x, y, live, inner):
        width = 1 << bits
        if op == 0:
            if (n := constant(y)) is not None and n >= width//2:
                return x-(width-n)  # Compilers subtract a small number by adding a large one.
            return x+y
        if op in (1, 2):
            return x-y if op == 1 else x*y
        if op in (3, 4, 5, 6):
            self.require(live, y != 0)
            if op in (4, 6):
                return x / self.operand(y, live, negative=True) if op == 4 else x % y
            if op == 3:
                self.require(live, Not(And(x == width//2, y == width-1)))
            # Signed quotients round toward zero. The remainder of MIN and -1 is zero.
            q, r = truncating_division(terms, self.operand(signed(x, bits), live), self.operand(signed(y, bits), live))
            return q if op == 3 else r
        if 10 <= op <= 14:
            if (count := constant(y)) is not None:
                return shifted(op, x, count % bits, bits)
            amount, result = self.amount(y, bits, live), IntVal(0)
            for k in reversed(range(bits)):
                result = If(amount == k, shifted(op, x, k, bits), result)
            return result
        name = ("and", "or", "xor")[op-7]
        for join in (machine_words.combine_flags, machine_words.with_flag):
            if (result := join(terms, name, x, y)) is not None:
                return result
        mask = constant(y)
        if mask is None and (other := constant(x)) is not None:
            mask, x, y = other, y, x
        if op == 7 and mask is not None:
            if mask & 7 == 5 and square(x):
                mask |= 2
            if mask & (mask+1) == 0:
                return x % (mask+1)
            unit = mask & -mask
            if mask & (mask+unit) == 0:  # A single run of ones.
                return (x % (mask+unit)) / unit * unit
            return bit_logic.Words(terms).masked(x, mask, bits, False)
        if op == 8 and (whole := machine_words.joined(terms, x, y, self.parts)) is not None:
            return whole
        if op in (7, 8) and inner and self.implied(live, And(0 <= x, x <= 1, 0 <= y, y <= 1)):
            return If((And if op == 7 else Or)(x != 0, y != 0), 1, 0)
        if op == 9:
            if x.eq(y):
                return IntVal(0)
            if mask == width-1:
                return width-1-x
            if mask is not None and mask & (mask+1) == 0:
                return x + mask - 2*(x % (mask+1))  # Complement just the low run of bits.
        return bit_logic.Words(terms).expand("&|^"[op-7], x, y, 0, width-1)

    def run(self):
        code = wasm_binary.Reader(self.data)
        slots = list(zip(self.params, self.raw))
        for _ in range(code.count(MAX_LOCALS)):
            count = code.count(MAX_LOCALS - len(slots))
            slots.extend([(code.width(), IntVal(0))] * count)
        slots.append((0, self.start))
        cases = []
        work = [(code.pos, 0, 0, (), TRUE, slots)]
        for state in work:
            self.trace(code, state, work, cases)
        if all(result is None for _, result, _ in cases):
            raise Invalid(f"{self.name} stops on every input")
        self.require(TRUE, Or(*(guard for guard, *_ in cases)))
        for guard, result, memory in cases:
            if result is not None and not is_false(guard):
                self.finish(guard, result, memory)

    def trace(self, code, state, work, cases):
        code.pos, previous, edges, outer, live, slots = state
        frames = [loop or Block() for loop in outer]
        stack = []
        or_value = xor_value = masked = None
        extended, tables, joined = {}, {}, {}

        def pop(expect=None):
            if not stack:
                raise Invalid("operand stack underflow")
            width, value = stack.pop()
            if expect is not None and width != expect:
                raise Invalid("wrong operand width")
            return value

        def push(width, value):
            stack.append((width, value % (1 << width)))

        def push_signed(width, value):
            # Keep the signed value for a later signed comparison of this very word.
            push(width, value)
            extended[id(stack[-1][1])] = stack[-1][1], value

        def as_signed(value, width):
            return extended[id(value)][1] if id(value) in extended else signed(value, width)

        def nonzero(word):
            if masked and word is masked[0]:
                return Not(masked[1])
            test = machine_words.predicate_bit(terms, word)
            if test is None and id(word) in joined:
                return Or(*(nonzero(part) for part in joined[id(word)][1:]))
            return Not(same(word, IntVal(0))) if test is None else test

        def same(x, y):
            """Test for equality, and if one side depends on a single byte, say which of its values pass."""
            for word, other in ((x, y), (y, x)):
                if id(word) in tables and (n := constant(other)) is not None:
                    _, tested, amount, values = tables[id(word)]
                    if self.keys(tested) <= self.keys(live) and (count := values.count(n)) <= 4:
                        return Or(*(amount == k for k, value in enumerate(values) if value == n)) if count else FALSE
            return x == y

        def flag(test):
            stack.append((32, If(test, 1, 0)))

        def table(index, bits, x, y):
            """What this gives for each amount of a shift or each value of a byte, on paths that passed the same tests."""
            if index >= 10 and constant(x) is not None and constant(y) is None:
                return live, self.amount(y, bits, live), [constant(shifted(index, x, k, bits) % (1 << bits)) for k in range(bits)]
            for word, other in ((x, y), (y, x)):
                if index in CONSTANTS and id(word) in tables and (k := constant(other)) is not None:
                    _, tested, amount, values = tables[id(word)]
                    if self.keys(tested) <= self.keys(live):
                        op = CONSTANTS[index]
                        return tested, amount, [(op(n, k) if word is x else op(k, n)) % (1 << bits) for n in values]
            return None

        def leave():
            cases.append((live, pop(self.results[0]) if self.results else IntVal(0), slots[MEMORY][1]))

        def loops():
            return [frame for frame in frames if isinstance(frame, Loop)]

        def write(memory):
            if any(MEMORY not in loop.changed for loop in loops()):
                raise Invalid("unexpected write inside a loop")
            slots[MEMORY] = 0, memory

        closed = False
        for steps in range(previous+1, MAX_INSTRUCTIONS+1):
            op = code.byte()
            if closed and op not in (0x05, 0x0b):
                raise Invalid("unexpected instructions after control transfer")
            if op in (0x03, 0xfc) or op in LOADS or op in STORES:
                live = self.restated(live)
            if op in (0x02, 0x03, 0x04):  # block, loop, if
                if len(frames) >= MAX_DEPTH or code.byte() != 0x40:
                    raise Invalid("expected an empty block type within the nesting limit")
                frame = Block()
                if op == 0x04:
                    test = nonzero(pop(32))
                    frame.otherwise = And(live, Not(test)), slots.copy()
                    live = And(live, test)
                if stack:
                    raise Invalid("block requires an empty incoming stack")
                if op == 0x03:
                    live = self.admitted(live)
                    frame = self.enter(live, slots, code, frames)
                frames.append(frame)
            elif op == 0x05:  # else
                if not frames or frames[-1].otherwise is None or stack:
                    raise Invalid("unexpected else or stack values")
                frame = frames[-1]
                frame.incoming.append((live, slots))
                (live, slots), frame.otherwise = frame.otherwise, None
                closed = False
            elif op == 0x0b:  # end
                if not frames:
                    if not closed:
                        leave()
                    break
                if stack:
                    raise Invalid("block leaves unexpected stack values")
                block, closed = frames.pop(), False
                if isinstance(block, Loop):
                    continue  # Only a branch goes back. Falling through leaves the loop.
                # Follow each path by itself while there are few of them. An open else keeps them together.
                if len(work) < MAX_PATHS and not any(f.otherwise is not None for f in frames):
                    states = (*block.incoming, *([block.otherwise] if block.otherwise else ()))
                    idle = self.outputs and loops() and all(slots[MEMORY][1] is saved[MEMORY][1] for guard, saved in states if not is_false(guard))
                    if not idle:
                        block.incoming, block.otherwise = list(states), None
                        while block.incoming and len(work) < MAX_PATHS:
                            guard, saved = block.incoming.pop()
                            if is_false(guard):
                                continue
                            if is_false(live):
                                live, slots = guard, saved
                            elif self.outputs and all(a[1].eq(b[1]) for a, b in zip(slots, saved)):
                                live = self.either(live, guard)
                            else:
                                kept = tuple(frame if isinstance(frame, Loop) else None for frame in frames)
                                work.append((code.pos, steps, edges, kept, guard, saved))
                live = self.merge(block, live, slots)
            elif op in (0x0c, 0x0d):  # br, br_if
                depth, edges = code.integer(), edges+1
                if depth >= len(frames) or edges > MAX_BRANCHES:
                    raise Invalid("invalid branch depth or too many branches")
                test = TRUE if op == 0x0c else nonzero(pop(32))
                if stack:
                    raise Invalid("branch carries unexpected stack values")
                closed = op == 0x0c
                taken = live if closed else And(live, test)
                target = frames[-depth-1]
                if isinstance(target, Loop):
                    self.again(target, taken, slots)
                    cases.append((taken, None, None))  # It ends, so this path has no result of its own.
                else:
                    target.incoming.append((taken, slots.copy()))
                live = FALSE if closed else And(live, Not(test))
            elif op in (0x00, 0x0f):  # unreachable, return
                if op == 0x00:
                    self.stop(live)
                    cases.append((live, None, None))
                else:
                    leave()
                if stack:
                    raise Invalid("unexpected operands at an early exit")
                live, closed = FALSE, True
            elif op == 0x01:
                continue
            elif op == 0x1a:  # drop
                pop()
            elif op == 0x1b:  # select
                test = pop(32)
                if not stack:
                    raise Invalid("missing select operands")
                bits = stack[-1][0]
                no, yes = pop(bits), pop(bits)
                stack.append((bits, If(nonzero(test), yes, no)))
            elif 0x20 <= op <= 0x22:  # local.get, set, tee
                index = code.integer()
                if index >= len(slots)-1:
                    raise Invalid("invalid local index")
                if op != 0x20:
                    if any(index not in loop.changed for loop in loops()):
                        raise Invalid("unexpected write inside a loop")
                    bits = slots[index][0]
                    value = pop(bits)
                    if bits == 32 and (self.regions or loops()):
                        value = self.unwrapped(value, live, value)
                    slots[index] = bits, value
                if op != 0x21:
                    stack.append(slots[index])
            elif op in LOADS and self.regions:
                bits, size, extend = LOADS[op]
                align, offset = code.integer(), code.integer()
                if align > 3 or 1 << align > size:
                    raise Invalid("invalid load alignment")
                value = self.load(pop(32), offset, size, live, slots[MEMORY][1])
                if extend:
                    push_signed(bits, signed(value, 8*size))
                else:
                    stack.append((bits, value))
                    if size == 1 and value.op == "read":
                        tables[id(value)] = value, TRUE, value, [*range(256)]  # This cell holds a byte on every path.
            elif op in STORES and self.outputs:
                bits, size = STORES[op]
                align, offset = code.integer(), code.integer()
                if align > 3 or 1 << align > size:
                    raise Invalid("invalid store alignment")
                value, address = pop(bits), pop(32)
                write(self.store(address, offset, size, value, live, slots[MEMORY][1]))
            elif op == 0xfc and self.outputs:  # memory.copy, memory.fill
                copies, indexes = bulk(code)
                if any(code.take(indexes)):
                    raise Invalid("expected the only memory")
                size, value, target = pop(32), pop(32), pop(32)
                write(self.move(target, value, size, live, slots[MEMORY][1]) if copies else
                      self.fill(target, size, value, live, slots[MEMORY][1]))
            elif op == 0x3f and self.regions:  # memory.size
                if code.byte() != 0:
                    raise Invalid("expected the only memory")
                stack.append((32, self.pages))
            elif op in (0x41, 0x42):
                bits = 32 if op == 0x41 else 64
                stack.append((bits, IntVal(code.integer(bits, signed=True) % (1 << bits))))
            elif op in (0x45, 0x50):  # eqz
                word = pop(32 if op == 0x45 else 64)
                known = id(word) in joined or machine_words.predicate_bit(terms, word) is not None
                flag(Not(nonzero(word)) if known else same(word, IntVal(0)))
            elif 0x46 <= op <= 0x5a:
                bits, rel = (32, op-0x46) if op < 0x50 else (64, op-0x51)
                y, x = pop(bits), pop(bits)
                if rel in (2, 4, 6, 8):
                    x, y = as_signed(x, bits), as_signed(y, bits)
                if or_value is not None and rel in (3, 5, 7, 9):  # unsigned lt, gt, le, ge
                    if rel in (5, 7):
                        x, y = y, x
                    less = machine_words.unsigned_less(terms, x, y, or_value)
                    flag(Not(less) if rel in (7, 9) else less)
                elif rel < 2:
                    flag(same(x, y) if rel == 0 else Not(same(x, y)))
                else:
                    flag(COMPARE[rel](x, y))
            elif 0x6a <= op <= 0x78 or 0x7c <= op <= 0x8a:
                bits, index = (32, op-0x6a) if op < 0x7c else (64, op-0x7c)
                y, x = pop(bits), pop(bits)
                if 3 <= index <= 6 and self.promised is not None:
                    # A caller who breaks a precondition can end the call here.
                    trap = And(live, y == 0)
                    if index == 3:
                        trap = And(live, Or(y == 0, And(x == 1 << (bits-1), y == (1 << bits)-1)))
                    self.stop(trap)
                    cases.append((trap, None, None))
                    live = And(live, Not(trap))
                if index == 11 and xor_value and x is xor_value[0]:
                    # An arithmetic shift can leave only copies of the sign bit.
                    _, narrow, a, b = xor_value
                    count = constant(y)
                    if count is not None and count % bits >= narrow-1:
                        push(bits, If(machine_words.xor_sign(a, b, narrow), -1, 0))
                        continue
                found = table(index, bits, x, y)
                if found is not None and len(found[2]) <= 64:
                    tested, amount, values = found
                    usual = max(values, key=values.count)
                    word = IntVal(usual)
                    for k in reversed(range(len(values))):
                        if values[k] != usual:
                            word = If(amount == k, values[k], word)
                    stack.append((bits, word))
                    tables[id(word)] = word, tested, amount, values
                    continue
                push(bits, self.binary(index, bits, x, y, live, bool(self.visits)))
                word = stack[-1][1]
                if found is not None:
                    tables[id(word)] = word, *found
                if index == 7 and or_value:
                    if (empty := machine_words.masked_or_zero(terms, x, y, or_value, bits)) is not None:
                        masked = word, empty
                elif index == 8:
                    or_value = joined[id(word)] = word, x, y
                elif index == 9:
                    xor_value = word, bits, x, y
            elif op == 0xa7:  # i32.wrap_i64
                push(32, pop(64))
            elif op == 0xac:  # i64.extend_i32_s, _u
                push_signed(64, as_signed(pop(32), 32))
            elif op == 0xad:
                push(64, pop(32))
            elif 0xc0 <= op <= 0xc4:  # sign extension of the low bits
                bits, narrow = ((32, 8), (32, 16), (64, 8), (64, 16), (64, 32))[op-0xc0]
                value = pop(bits)
                push_signed(bits, signed(value % (1 << narrow), narrow))
                if xor_value and value is xor_value[0]:
                    _, prior, a, b = xor_value
                    xor_value = stack[-1][1], min(prior, narrow), a, b
            else:
                raise unsupported(op, code)
        else:
            raise Invalid("function exceeds the instruction budget")
        code.finish()
        if stack:
            raise Invalid("extra operands at function end")

    # Results.

    def stop(self, guard):
        """A trap may refuse a slice that reaches past the end of memory, or a broken precondition."""
        self.ask(self.given(guard), self.simplify(self.kept(Not(self.valid if self.regions else TRUE))))

    def settle(self):
        """A weak postcondition can admit two implementations. Show that it does not, or compare with the source."""
        how, fn = self.entry["result_check"], self.fn
        self.expected = None
        if how == "definition":
            if equation(fn) is None or self.outputs:
                raise Invalid(f"the contract of {self.name} is not an equation for its result")
        elif how == "unique_contract":
            known, sides, results, same = exact_result.permitted(self, fn)
            facts = [*known, *sides[0], *sides[1]]
            for claim in (*([results[0] == results[1]] if results else ()), *same):
                self.ask(facts, claim)
        elif how == "body":
            if self.outputs:
                raise Invalid(f"the body of {self.name} says nothing about its slices")
            try:
                raw, self.expected = exact_result.Expansion(self.spec.program).filled(fn, self.inputs, self.parts)
            except kernel.Invalid as exc:
                raise Invalid(f"cannot follow the body of {self.name}. {exc}") from exc
            if not raw.eq(self.expected):
                self.ask([*self.domain, *([] if self.promised is None else [self.promised])], raw == self.expected)
        else:
            raise Invalid("expected one of the three ways to settle a result")

    def finish(self, guard, result, memory):
        """One way to return. The caller finds the promised result and memory."""
        if self.regions:
            self.require(guard, self.valid)
        after = {name: replace(self.inputs[name], data=memory.within(region)) for name, region in self.outputs.items()}
        out = None
        if self.fn.result != "Unit":
            result = self.exact(result, guard)
            if self.visits:
                result = self.chosen(result, guard)
            flag = machine_words.predicate_bit(terms, result) if self.fn.result == "Bool" else None
            out = self.simplify(self.spec.decode(result, self.fn.result) if flag is None else flag)
            # A narrow result fills its whole word. In particular, true is the number 1 and never 2.
            self.require(guard, result == (If(out, 1, 0) if self.fn.result == "Bool" else out % (1 << self.results[0])))
            after["out"] = out
        check = self.contract()
        for clause in self.fn.post:
            for part in machine_words.conjuncts(terms, check.predicate(clause, {**self.inputs, **after}, self.inputs)):
                self.require(guard, self.kept(part))
        if self.expected is not None:
            self.require(guard, self.kept(out == self.expected))

    def caller(self, pages):
        """Some call has to keep its promises and fit in memory, or the proof says nothing about any result."""
        most = pages[1]*PAGE
        if self.promised is None or len(self.regions) < (2 if most >= 1 << 32 else 1):
            return None
        return terms.encode([*(self.bounded(word, bits) for word, bits in self.parts if ("Int", word.args[0]) in self.first),
                             pages[0] <= self.pages, self.pages <= pages[1], self.valid, self.promised])

    def check(self, pages):
        self.first = {("Int", word.args[0]) for word, _ in self.parts}
        self.settle()
        self.run()
        if next(self.proofs, None) is not None or next(self.loops, False) is not False:
            raise Invalid(f"{self.name} has a proof that nothing asks for")
        question = self.caller(pages)
        if (question is None) != ("caller" not in self.entry):
            raise Invalid(f"expected an example of a call only where {self.name} needs one")
        if question is not None:
            try:
                if self.asked is not None:
                    self.asked.append({"checker": "ranges", "nodes": question, "witness": self.entry["caller"]})
                range_kernel.check(question, self.entry["caller"], kernel.Budget(), witness=True)
            except (kernel.Invalid, RecursionError) as exc:
                raise Invalid(f"the example of a call of {self.name} does not check. {exc}") from exc


def checked_shape(cert, names):
    """Read the outside of a certificate. Every field has one place and one type."""
    if type(cert) is not dict or set(cert) != {"format", "functions"} or cert["format"] != FORMAT:
        raise Invalid(f"expected a code certificate in the {FORMAT} format")
    rows = cert["functions"]
    if type(rows) is not list or [row.get("name") if type(row) is dict else None for row in rows] != list(names):
        raise Invalid("expected one proof for each export, in order")
    fields = {"name", "body_sha256", "result_check", "loops", "proofs"}
    for row in rows:
        if set(row) not in (fields, fields | {"caller"}) or type(row["loops"]) is not list or type(row["proofs"]) is not list:
            raise Invalid("unknown or missing field in a code certificate")
        digest = row["body_sha256"]
        if type(digest) is not str or len(digest) != 64 or digest.strip("0123456789abcdef"):
            raise Invalid("expected the lowercase SHA-256 of each function body")
    return rows


def verify_code_cert(code, spec, cert, *, asked=None):
    """Check every export of a library against its contract, or raise Invalid. Nothing here searches for a proof."""
    rows = checked_shape(cert, spec.exports)
    try:
        module = wasm_binary.read(code, {name: spec.signature(name) for name in spec.exports})
        for row in rows:
            data = module.bodies[row["name"]]
            if row["body_sha256"] != sha256(data).hexdigest():
                raise Invalid(f"the code of {row['name']} differs from the code that this certificate is about")
            Function(spec, row["name"], data, row, asked=asked).check(module.pages)
    except (wasm_binary.Invalid, kernel.Invalid, Rejected, RecursionError) as exc:
        raise Invalid(f"cannot check this WebAssembly module. {exc}") from exc
    return {"format": FORMAT, "functions": len(rows)}


# Everything below looks for proofs, so the checker above never calls it.

REMAINDERS = ("mod", "div")  # every one of these by an unknown number


def key(term):
    return tuple(terms.encode_value(term))


def parts_of(term):
    return [arg for arg in term.args if isinstance(arg, Term)]


def about(term):
    return {name for _, name in named(term)}


class Finder:
    """Find the steps of one proof. Check each with the rules above before anyone relies on it."""

    def __init__(self, facts, goal, scope, *, asked=None):
        more, self.goal, names = opened(goal, scope)
        self.known = [*conjuncts(facts), *more]
        self.scope = scope | {("Int", name) for name in names}
        self.names = names
        self.steps = []
        self.under = None  # what every new lemma assumes
        self.thorough = False  # whether to try every index after the likely ones
        self.where = {}
        self.facts = {}  # what each fact is about
        for i, fact in enumerate(self.known):
            self.where.setdefault(key(fact), i)

    def attempt(self, use, target, local=(), free=(), work=kernel.MAX_WORK, rules=CHECKERS[::-1]):
        """One step that settles a question, or None."""
        from . import integer_search, local_ranges
        have, use = [*self.known, *local], sorted(set(use))
        try:
            nodes = terms.encode([*(have[i] for i in use), Not(target)])
            if free:
                if not (spots := self.spots(nodes, free)):
                    return None  # The same question comes without this.
                nodes = question([have[i] for i in use], target, spots)
            else:
                spots = []
        except kernel.Invalid:
            return None
        ranged = any(node[0] == "forall" for node in nodes)
        for rule in rules:
            if ranged and rule == "linked":
                continue
            try:
                if rule == "ranges" and ranged and (found := self.at_names(nodes, work)) is not None:
                    pass
                elif rule == "ranges":
                    try:
                        found, _ = local_ranges.search(nodes, kernel.Budget(work), focused=True)
                    except kernel.Unsupported:
                        if not self.thorough:
                            raise
                        found, _ = local_ranges.search(nodes, kernel.Budget(work))
                    if found is None:
                        return None  # Some state meets the facts and breaks the claim.
                else:
                    lowered = slice_terms.lower(nodes)
                    found = integer_search.refutation(division_kernel.InstructionProblem(lowered, kernel.Budget(work)), kernel.Budget(work))
                found = plain(found)
                refute(rule, nodes, found, kernel.Budget())
                return {"checker": rule, "use": use, "refutation": found, **({"free": spots} if spots else {})}
            except (kernel.Invalid, RecursionError):
                continue
        return None

    def at_names(self, nodes, work):
        """What every range says about the new indices, if that alone settles the question."""
        from . import integer_search
        try:
            ground = range_kernel.Ground(nodes, kernel.Budget(work))
            places = [ground.ids[node] for node in nodes if node[0] == "Int" and node[1].startswith("$i") and node in ground.ids]
            for claim in list(ground.claims):
                for place in places:
                    ground.instance([claim, place])
            if ground.actions:
                return {"instances": ground.actions, "steps": integer_search.refutation(ground.problem(), kernel.Budget(work))}
        except kernel.Invalid:
            pass
        return None

    def spots(self, nodes, free):
        """Where some parts are in a question."""
        at, places = {node: i for i, node in enumerate(nodes)}, set()
        if free is REMAINDERS:
            # What other facts say about each remainder is all that matters.
            _, unbound = sorts(nodes)
            return [i for i, node in enumerate(nodes) if node[0] in ("mod", "div") and nodes[node[2]][0] != "int" and not unbound[i]]
        for part in free:
            if part.op in LEAVES:
                continue
            moved = {}
            for i, (op, *args) in enumerate(terms.encode_value(part)):
                leaf = op in LEAVES or op == "bound"
                node = (op, *args) if leaf else (op, args[0], moved.get(args[1])) if op == "read" else (op, *(moved.get(a) for a in args))
                moved[i] = at.get(node)
            if moved[i] is not None:
                places.add(moved[i])
        return sorted(places)

    def add(self, claim, use=None, free=(), work=kernel.MAX_WORK, rules=("ranges",)):
        """Prove a lemma, or return None. The answer is its place among the facts."""
        if (at := self.where.get(key(claim))) is not None:
            return at
        if self.under is not None:
            claim = Implies(self.under, claim)
            free = [*free, self.under] if free and free is not REMAINDERS else free
            if (at := self.where.get(key(claim))) is not None:
                return at
        local, target, _ = opened(claim, self.scope, len(self.names))
        size = len(self.known)
        extra = list(range(size, size+len(local)))
        for some in self.choices(target, local) if use is None else [use]:
            step = self.attempt([*some, *extra], target, local, free, work, rules)
            if step is not None:
                self.steps.append({**step, "claim": plain(terms.encode_value(claim))})
                self.known.append(claim)
                self.where[key(claim)] = size
                return size
        return None

    def choices(self, target, local=(), *, ranged=False):
        """Which facts to try, those about the same names first."""
        rows = []
        for i, fact in enumerate(self.known):
            if i not in self.facts:
                ops = {node[0] for node in terms.encode_value(fact)}
                self.facts[i] = about(fact), "forall" in ops, "read" in ops
            words, whole, reads = self.facts[i]
            if ranged or not whole:
                rows.append((i, words, reads))
        names, tried = about(And(target, *local)), []
        close = set().union(names, *(words for _, words, _ in rows if words & names and len(words) <= 3))
        # What a cell holds says nothing about where another one is.
        for some in ([i for i, words, _ in rows if words <= names], [i for i, words, _ in rows if words <= close],
                     [i for i, _, reads in rows if not reads], [i for i, *_ in rows]):
            if some not in tried:
                tried.append(some)
                yield some

    def finish(self, use=None, free=(), work=kernel.MAX_WORK, *, ranged=False, rules=CHECKERS[::-1]):
        """Prove the claim itself. Return all steps or None."""
        for some in self.choices(self.goal, ranged=ranged) if use is None else [use]:
            step = self.attempt(some, self.goal, (), free, work, rules)
            if step is not None:
                return self.needed(step)
        return None

    def needed(self, last):
        """The steps that the last one rests on, with every fact at its new place."""
        steps, base = [*self.steps, last], len(self.known)-len(self.steps)
        wanted = {len(steps)-1}
        for i in reversed(range(len(steps))):
            if i in wanted:
                wanted.update(k-base for k in steps[i]["use"] if base <= k < base+i)
        order = sorted(wanted)
        place = {base+old: base+new for new, old in enumerate(order)}
        # What a lemma assumes comes after everything that was known at the time.
        return [{**steps[i], "use": [k if k < base else place[k] if k < base+i else k-i+new for k in steps[i]["use"]]}
                for new, i in enumerate(order)]

    # The search for a long claim replaces equal parts from the inside out. Each
    # replacement here becomes a lemma, and so does what that means for the whole.

    def equal(self, old, new, reasons=(), free=(), more=()):
        """A lemma that two parts are the same, by the reasons given."""
        if key(old) == key(new):
            return True
        claim = old == new
        if (at := self.lookup(claim)) is not None:
            return at
        reasons = sorted({i for i in reasons if i is not True})
        for hide in (free, *more, ()):
            if (at := self.add(claim, reasons, hide)) is not None:
                return at
        if old.op == new.op == "mod" and key(old.args[1]) == key(new.args[1]):
            return self.by_cases(claim, old, new, reasons)
        return None

    def lookup(self, claim):
        """Where a claim is among the facts, by itself or under what is assumed now."""
        at = self.where.get(key(claim))
        return at if at is not None or self.under is None else self.where.get(key(Implies(self.under, claim)))

    def by_cases(self, claim, old, new, reasons, given=None):
        """Equal numbers have equal remainders. Compare the quotients, smaller, equal and larger."""
        (x, w), (y, _) = old.args, new.args
        positive = self.add(w > 0)
        if positive is None:
            return None
        if given is not None:
            whole = Implies(given, x == y)
            if (at := self.add(whole, reasons, [given]) or self.add(whole, reasons)) is None:
                return None
            reasons = [at]
        gap = Term("Int", "div", x, w)-Term("Int", "div", y, w)
        found = []
        for case in (gap < 0, gap == 0, gap > 0):
            test = case if given is None else And(given, case)
            for hide in ([x, y, *([] if given is None else [given])], [*parts_of(x), *parts_of(y)], ()):
                at = self.add(Implies(test, claim), sorted({*reasons, positive}), hide)
                if at is not None:
                    break
            else:
                return None
            found.append(at)
        return self.add(claim if given is None else Implies(given, claim), found, [old, new, gap])

    def by_order(self):
        """Two results of a search for a first match are the same, since neither one comes before the other."""
        if self.goal.op != "=" or self.goal.args[0].ty != "Int":
            return None
        a, b = self.goal.args
        self.thorough = True
        # Each range also says something about both of the results.
        for whole in exact_result.outermost(terms, And(*self.known)):
            for place in (a, b):
                self.add(Implies(whole, exact_result.instance(terms, whole, place)), [])
        everything = range(len(self.known))
        if (sides := [self.add(Not(test), everything) for test in (a < b, b < a)]) and None not in sides:
            return self.finish(sides)
        return None

    def replay(self, log, whole):
        """Follow a recorded search for a claim that is true. The answer is the place of its lemma, or None."""
        from . import merging
        became, choices = {}, {}
        goal, reasons, restated = whole, [], []

        def stage(whole, rebuild, reason):
            """Replace parts from the inside out, with a lemma for each one that changes."""
            now, why = {}, {}
            for part in merging.parts(whole) or ():
                kids = parts_of(part)
                new = rebuild(part, now)
                mine = [why[id(kid)] for kid in kids]
                fresh = [now[id(kid)] for kid in kids]
                deep = [inner for kid in fresh for inner in parts_of(kid)]
                at = self.equal(part, new, mine, [*kids, *fresh], ([*kids, *deep],))
                if at is None:
                    return None
                last, then = reason(new)
                if then is None:
                    return None
                if at is not True and then is not True and key(part) != key(last):
                    at = self.equal(part, last, [at, then], [part, new, last])
                elif at is True:
                    at = then
                if at is None:
                    return None
                now[id(part)], why[id(part)] = last, at
            return now[id(whole)], why[id(whole)]

        def flat(new):
            last = became.get(key(new), new)
            kids = parts_of(new)
            return last, self.equal(new, last, (), [*kids], ([inner for kid in kids for inner in parts_of(kid)],))

        def related(new):
            last = became.get(key(new), new)
            if key(last) == key(new):
                return new, True
            return last, self.remainder(new, last, became, choices)

        def settled(claim):
            while True:
                for hide in (REMAINDERS, ()):
                    if (at := self.add(claim, None, hide)) is not None:
                        return at
                if not restated:
                    return None
                # The search saw some facts in another form. Derive those only now.
                for old, new in restated:
                    if (at := self.lookup(old)) is not None and self.lookup(new) is None:
                        same = [i for i, fact in enumerate(self.known) if fact.op == "=" and fact.args[0].op == "mod"]
                        self.add(new, [at]) or self.add(new, [at, *same])
                restated.clear()

        def merged(new):
            last = became.get(key(new), new)
            if key(last) == key(new):
                return new, True
            if last.op == "bool":
                fact = settled(new if last.args[0] else Not(new))
                return last, fact if fact is None else self.equal(new, last, [fact], [new])
            return last, settled(new == last)

        for event, *data in log:
            if event == "part":
                _, new, last = data
                became[key(new)] = last
            elif event == "change":
                became[key(data[0])] = data[1]  # The last word on this part.
            elif event == "choice":
                old, pick, result = data
                choices[key(old)] = pick, result
                became[key(old)] = result
            elif event == "learn":
                facts, claim, cases = data
                use = [at for fact in facts if (at := self.lookup(fact)) is not None]
                found = [self.add(claim if case is None else Implies(case, claim), use) for case in cases]
                if None not in found and len(found) > 1:
                    self.add(claim, found, [parts_of(cases[0])[0]])
                if claim.op == "=>" and claim.args[1].op == "=" and (at := self.lookup(claim)) is not None and (first := self.lookup(claim.args[0])) is not None:
                    self.add(claim.args[1], [at, first], [claim.args[0], *parts_of(claim.args[1])])
                    if claim.args[1].args[0].op == "mod":
                        became.setdefault(key(claim.args[1].args[0]), claim.args[1].args[1])
            elif event in ("flat", "related", "merged"):
                rebuild, reason = {"flat": (merging.rebuilt, flat), "related": (same_shape, related), "merged": (merging.rebuilt, merged)}[event]
                if event != "merged":
                    restated += [(old, new) for old, new in zip(data[0][:-1], data[1]) if key(old) != key(new)]
                if (found := stage(goal, rebuild, reason)) is None:
                    return None
                new, at = found
                if at is not True:
                    reasons.append((goal, new, at))
                goal, became = new, {}
            elif event == "side":
                return None
        if goal.op == "bool" and goal.args[0]:
            truth = []
        else:
            if (at := settled(goal)) is None:
                return None
            truth = [at]
        ways = [part for old, new, _ in reasons for part in (old, new)]
        return self.add(whole, sorted([*truth, *(at for *_, at in reasons)]), ways) if reasons else truth[0]

    def remainder(self, new, last, became, choices):
        """Why a remainder is the same as what stands for it."""
        if key(new) == key(last):
            return True
        if (at := self.lookup(new == last)) is not None:
            return at
        if key(new) not in choices:
            return self.equal(new, last)
        from . import remainders
        (pick, _), found, sides = choices[key(new)], [], []
        test, *arms = pick.args
        for arm, given in zip(arms, (test, Not(test))):
            whole = remainders.rebuilt(new.args[0], {id(part): arm for part in remainders.ordered(new.args[0]) if key(part) == key(pick)}) % new.args[1]
            step = self.by_cases(new == whole, new, whole, [], given)
            result = became.get(key(whole), whole)
            then = self.remainder(whole, result, became, choices)
            if step is None or then is None:
                return None
            sides += [whole, result]
            found += [step, then]
        return self.equal(new, last, found, [new, test, *sides])

    def assume(self, test):
        """Whatever comes next assumes this as well. Returns what to go back to."""
        before, self.under = self.under, test if self.under is None else And(self.under, test)
        return before

    def prove(self, claim, search, indices):
        """A lemma for a claim that takes many steps. Split it at each store first, and then follow a search."""
        from . import range_split
        if (at := self.add(claim, None, (), 200_000)) is not None:
            return at
        for index in indices:
            if (found := range_split.choice(claim, index)) is not None:
                return self.at_store(claim, search, indices, index, *found)
        for index in indices:
            for i, fact in enumerate(self.known.copy()):
                if (ranged := range_split.ranged(terms, fact)) is not None:
                    # What a range says about this very index.
                    guard, name, covered, says = ranged
                    here = lambda term: address_ranges.put(terms, term, name, index)
                    self.add(Implies(And(*conjuncts([guard]), *conjuncts([here(covered)])), here(says)), [i])
        if (at := self.add(claim, None, (), 200_000)) is not None:
            return at
        # The ranges have had their say, and that search is about plain facts.
        facts = [*self.known, *([] if self.under is None else conjuncts([self.under]))]
        gone = {index.args[0] for index in indices}-about(claim)  # No sample state has a value for these.
        answer, log = search([fact for fact in facts if not gone & about(fact) and not any(node[0] == "forall" for node in key(fact))], claim)
        return self.replay(log, claim) if answer is True else None

    def at_store(self, claim, search, indices, index, term, place):
        """Either the index is the one that was written last, or the bytes from before count."""
        from . import range_split
        _, new, old = term.args
        there = index == place
        first, rest = (range_split.swap(terms, claim, [(term, side)]) for side in (new, old))
        moved = address_ranges.put(terms, first, index, place)
        for fact in self.known.copy():
            if index.args[0] in about(fact) and len(key(fact)) < 40:
                self.add(address_ranges.put(terms, fact, index, place), None, (), 200_000)
        # The lemmas about one case only distract from the other, so the one with fewer goes first.
        before = self.assume(Not(there))
        ways = [self.walk(claim, rest), self.prove(rest, search, indices)]
        self.under = before
        if None in ways or (at := self.prove(moved, search, indices)) is None:
            return None
        self.assume(there)
        ways += [self.walk(claim, first), self.walk(first, moved)]
        self.under = before
        if None in ways:
            return None
        return self.add(claim, [at, *(way for way in ways if way is not True)], [claim, first, rest, moved, there])

    def walk(self, old, new):
        """A lemma that two parts are the same, by way of the parts inside them."""
        if key(old) == key(new):
            return True
        if (at := self.lookup(old == new)) is not None:
            return at
        alike = old.op == new.op and len(old.args) == len(new.args) and old.op not in LEAVES
        if not alike or len(key(old)) <= 12:
            for hide in (() if alike else ([*parts_of(old)[1:], new], ())):
                if (at := self.add(old == new, [], hide, 200_000)) is not None:
                    return at
        if not alike:
            return self.add(old == new)
        ways = [self.walk(a, b) for a, b in zip(parts_of(old), parts_of(new))]
        return None if None in ways else self.equal(old, new, ways, [*parts_of(old), *parts_of(new)])


class Producer(Function):
    """Answer each question by a search, and keep the proof for the certificate.

    The questions come from the checker itself, so both always ask the same ones.
    """

    def __init__(self, spec, name, data, proof):
        super().__init__(spec, name, data, {"proofs": [], "loops": [], "result_check": proof.result_check})
        self.proof, self.seen = proof, {}
        for at, loop in proof.recorder:
            self.seen.setdefault(at, []).append(loop)
        self.used, self.renamed, self.rows = {}, {}, []
        self.answers = []
        self.pool, self.lemmas, self.factors = None, {}, {}
        self.memo = {}

    def imagine(self, guard=None, words=()):
        """States in which some facts hold. One where a claim fails saves a hopeless search."""
        from . import loop_samples
        if self.pool is None:
            self.pool = loop_samples.Pool(terms)
        self.pool.states.extend(loop_samples.imagined(self, guard, words))

    def next(self, facts, goal, needed):
        question = tuple(map(id, facts)), key(goal)
        if question not in self.memo:
            self.memo[question] = facts, self.answer(facts, goal, needed)
        answer = self.memo[question][1]
        if needed and answer == 0:
            raise Invalid(f"found no proof of a claim about {self.name}")
        self.answers.append(answer)
        return answer

    def answer(self, facts, goal, needed):
        from . import linked_integer
        if self.pool is None:
            self.imagine()
        # A state says nothing about slices that a contract joins.
        if not any(node[0] == "lambda" for claim in (goal, *facts) for node in terms.encode_value(claim)) and self.pool.refutes(facts, goal):
            return 0
        finder = Finder(facts, goal, set().union(*map(self.names, facts), self.names(goal)))
        hard = needed or self.outputs
        for work in (100_000, 1_000_000) if hard else (200_000,):
            for ranged in (False, True):
                if (steps := finder.finish(work=work, ranged=ranged)) is not None:
                    return steps
        if not hard:
            return 0

        def search(facts, claim):
            log = []
            return linked_integer.alike(self, facts, claim, recorder=log), log

        if (steps := finder.by_order()) is not None:
            return steps
        indices = [Int(name) for name in finder.names]
        at = finder.prove(finder.goal, search, indices)
        steps = None if at is None else finder.finish([at], [finder.goal]) or finder.finish([at])
        if steps is None and needed:
            steps = finder.finish(work=2*kernel.MAX_WORK, ranged=True)
        return steps or 0

    def next_loop(self, live, slots, changed, code):
        found = self.seen.get(code.pos)
        if found is None:
            raise Invalid(f"found no facts about a loop in {self.name}")
        turn = self.used[code.pos] = self.used.get(code.pos, -1)+1
        self.recorded = loop = found[min(turn, len(found)-1)]
        row = None
        if loop.measure is not None:
            state = [(bits, Int(f"local:{i}")) for i, (bits, _) in enumerate(slots[:MEMORY])]
            memories = tuple((region, terms.Array(f"memory:{i}", "Int", "Int")) for i, region in enumerate(self.outputs.values()))
            state.append((0, linked_memory.Unknown(terms, self.memory, memories)))
            # The search simplifies what it finds, so tell it how wide each local is.
            parts = self.proof.parts
            self.proof.parts = [*parts, *((word, bits) for bits, word in state[:MEMORY])]
            try:
                row = {"facts": [self.encoded(fact(state)) for fact in loop.facts], "measure": self.encoded(loop.measure(state))}
            finally:
                self.proof.parts = parts
        self.rows.append(row)
        return row

    def encoded(self, claim):
        """A claim of the search with the checker's own names."""
        seen = {}

        def visit(term):
            if not isinstance(term, Term):
                return term
            if id(term) not in seen:
                if term.op == "Int":
                    seen[id(term)] = Int(self.renamed.get(term.args[0], term.args[0]))
                else:
                    args = [visit(arg) for arg in term.args]
                    if term.op == "read":
                        args[0] = self.renamed.get(args[0], args[0])
                    seen[id(term)] = type(term)(term.ty, term.op, *args)
            return seen[id(term)]

        return plain(terms.encode_value(visit(claim)))

    def enter(self, live, slots, code, frames):
        loop = super().enter(live, slots, code, frames)
        if loop.measure is not None:
            words = []
            for i in loop.changed:
                now, then = slots[i][1], self.recorded.head[i][1]
                if i == MEMORY:
                    self.renamed.update((b[1].args[0], a[1].args[0]) for a, b in zip(now.changed, then.changed))
                else:
                    self.renamed[then.args[0]] = now.args[0]
                    words.append(now)
            self.imagine(live, words)
            self.remember()
        return loop

    def remember(self):
        """States that the search saw, with the checker's own names. Real runs of a loop tell the most."""
        from . import loop_samples
        if self.proof.pool is None:
            return
        name = lambda names: {self.renamed.get(old, old): value for old, value in names.items()}
        self.pool.states.extend(loop_samples.State(name(state.words), name(state.cells), state.points)
                                for state in self.proof.pool.states)

    def example(self, pages):
        """A call that keeps every promise, if the checker asks for one."""
        from . import local_ranges
        self.first = {("Int", word.args[0]) for word, _ in self.parts[:self.count]}
        if (question := self.caller(pages)) is None:
            return {}
        share = pages[1]*PAGE // len(self.regions)
        apart = [And(start == i*share, length <= share) for i, (start, length) in enumerate(self.regions)]
        names = range_kernel.inputs(question)
        for hint in (apart, []):
            try:
                nodes = terms.encode([decode(plain(question), {(kind, name) for kind, name in names}), *hint])
                proof, found = local_ranges.search(nodes, kernel.Budget(4*kernel.MAX_WORK), focused=True)
                if proof is None:
                    values = dict(zip(range_kernel.inputs(nodes), found[0], strict=True))
                    proof, _ = local_ranges.search(question, kernel.Budget(4*kernel.MAX_WORK), values=[values[name] for name in names], hints=found[1])
                    range_kernel.check(question, proof, kernel.Budget(), witness=True)
                    return {"caller": plain(proof)}
            except kernel.Invalid:
                continue
        raise Invalid(f"found no call of {self.name} that keeps its promises")

    def produce(self, pages):
        self.count = len(self.parts)
        self.settle()
        self.run()
        return {"name": self.name, "body_sha256": sha256(self.data).hexdigest(), "result_check": self.entry["result_check"],
                "loops": self.rows, "proofs": self.answers, **self.example(pages)}


def produce(code, spec, seen):
    """Make the certificate of a library that wasm_proof has just checked. seen holds what it recorded."""
    try:
        module = wasm_binary.read(code, {name: spec.signature(name) for name in spec.exports})
        rows = [Producer(spec, name, module.bodies[name], seen[name]).produce(module.pages) for name in spec.exports]
    except (kernel.Invalid, Rejected, RecursionError) as exc:
        raise Invalid(f"found no proof that takes no search. {exc}") from exc
    return {"format": FORMAT, "functions": rows}


def same_shape(term, now):
    args = [now[id(arg)] if isinstance(arg, Term) else arg for arg in term.args]
    return term if all(a is b for a, b in zip(args, term.args)) else type(term)(term.ty, term.op, *args)


def plain(value):
    """Evidence as it will be in the file."""
    return [plain(item) for item in value] if isinstance(value, (list, tuple)) else {k: plain(v) for k, v in value.items()} if isinstance(value, dict) else value
