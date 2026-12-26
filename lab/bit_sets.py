"""Check words as sets of 64 bit positions.

bit_logic.py treats a word as an integer. Bit k is (x / 2^k) % 2, and a shift by
a variable count is 64 nested choices. That suits literal masks. It is no use
for a claim about bit k of a|b, whatever k is.

Here an unknown u64 is 64 unknown bits. Its value is the sum of the bits that
are on. Each operation then says where its bits come from, without arithmetic.

These rules are exact, like the ones that they stand in for. Every choice of 64
bits is one word and every word is one choice, so a word whose value and bits
disagree cannot even be written down. A counterexample is always a real one.

Sets.made says how each word came about. Whatever integers its inputs are:

1. The value of the word is from 0 through 2^64-1.
2. bit(x,p) holds exactly if (x / 2^p) % 2 is 1, for each p from 0 through 63.

A u64 that is only known as an integer, such as an element of a vector or
u64(n), keeps the rules of bit_logic.py.
"""

import operator

if __package__:
    from .bit_logic import SHIFTS, WIDTH, Words
    from .focus_proof import Failure
    from .induction import preorder
else:
    from bit_logic import SHIFTS, WIDTH, Words
    from focus_proof import Failure
    from induction import preorder

FULL = 2**WIDTH-1
LONGER = 2_000_000  # The work that Z3 may do on a question with 64 parts.
# The bits that one function may ask for, and the length of a chain of words made from each other. A chain with two
# computed shifts per step asks for twice as many bits with each step. Real functions need about 3,000 bits.
BITS, DEEP = 50_000, 150
CALLS = {"mark_byte", "mark_any", "trailing_zeros"}


def computed(node):
    """Does this use a bit of a u64 at a computed position?"""
    if node.kind == "call" and node.args[0].text in CALLS:
        return True
    if node.kind == "binary" and node.ty == "u64" and node.args[1].text in SHIFTS and node.args[2].kind != "number":
        return True
    return any(map(computed, node.args))


def types(program, item, called):
    """The types of the values in this function or record and in the contracts that it uses, with all their parts."""
    if item.symbol in program.layouts:
        todo = [item.symbol]
    else:
        todo = [ty for fn in (item, *called) for ty in (fn.result, *(ty for _, ty, _ in fn.params))]
        todo += [node.args[0].text for node in preorder(item.node) if node.kind == "call"]  # It can make a record.
    found = set()
    while todo:
        if (ty := todo.pop()) not in found:
            found.add(ty)
            todo += (*program.records.get(ty, {}).values(), *program.unions.get(ty, {}).values(),
                     *program.options.get(ty, ()), *program.results.get(ty, ()))
    return found


def wanted(program, item, *, body=True):
    """Does this function or record, or a contract or record rule that it relies on, call for these rules?

    Without the body, only the contract counts.
    """
    if item.symbol in program.static.expressions:
        return False  # A lifted lambda is a template for its callers. It cannot hold a constant of its own.
    if body:
        own, todo = [item.node], [*program.runtime_calls[item.symbol]]
        todo += (site.text for site in program.equations.sites[item.symbol])
    elif item.symbol in program.layouts:
        own, todo = [], []  # See types.
    else:
        own, todo = item.node.args[3:-1], [*program.equations.header[item.symbol]]
    names = set()
    while todo:  # A contract can use a function whose own contract uses another one.
        if (name := todo.pop()) not in names:
            names.add(name)
            todo += program.equations.header[name]
    called = [program.functions[name] for name in names]
    clauses = [clause for other in called for clause in other.node.args[3:-1]]
    ruled = {name for name, record in program.layouts.items() if record.invariant and computed(record.invariant)}
    return any(map(computed, (*own, *clauses))) or bool(ruled and ruled & types(program, item, called))


class Sets(Words):
    sets = True
    spelled = False

    def __init__(self, check):
        super().__init__(check.ops)
        self.check = check
        self.made = {}
        self.sources = {}
        self.others = set()
        self.closed = set()
        self.deep = {}
        self.found = {}
        self.same = {}
        self.lowest = {}
        self.numbers = {}
        self.claims = []
        self.keep = []  # An expression in here never gives up its key.

    def key(self, x):
        """A number for an expression. Equal expressions share it, with or without Z3."""
        if hasattr(x, "get_id"):
            return x.get_id()
        if id(x) not in self.numbers:
            shape = x.op, *(self.key(part) if hasattr(part, "op") else part for part in x.args)
            self.numbers[id(x)] = x, self.numbers.setdefault(shape, len(self.numbers))
        return self.numbers[id(x)][1]

    def parts(self, x, op, kind):
        """The parts of an expression if it is of this kind, with or without Z3."""
        if hasattr(x, "get_id"):
            return x.children() if self.ops.is_app_of(x, getattr(self.ops, kind)) else ()
        return x.args if x.op == op else ()

    def word(self, x):
        """Is this a literal or a word in made? A choice between two words is one as well."""
        if self.ops.is_int_value(x):
            return 0 <= x.as_long() <= FULL
        key = self.key(x)
        if key not in self.made and key not in self.others:
            parts = self.parts(x, "if", "Z3_OP_ITE")
            if parts and self.word(parts[1]) and self.word(parts[2]):
                self.note(x, "if", *parts)
            else:
                self.keep.append(x)
                self.others.add(key)
        return key in self.made

    def fits(self, x, lo, hi):
        if (lo, hi) == (0, FULL):
            if self.word(x):
                return self.ops.BoolVal(True)
            y, *rest = self.parts(x, "-", "Z3_OP_SUB") or (x,)
            if len(rest) == 1 and self.ops.is_int_value(rest[0]) and rest[0].as_long() == 1 and self.word(y):
                return self.ops.Not(self.equal(y, self.ops.IntVal(0)))  # Only 0 has no word before it.
        return super().fits(x, lo, hi)

    # How a program makes a word.

    def origins(self, op, *parts):
        """The words that a word was made from."""
        return () if op == "given" else parts[:1] if op in SHIFTS else parts[1:] if op == "if" else parts

    def note(self, x, *how):
        key = self.key(x)
        if key not in self.made:
            self.keep.append(x)
            self.made[key] = how
            self.deep[key] = 1+max((self.deep.get(self.key(part), 0) for part in self.origins(*how)), default=0)
            self.stop(self.deep[key] > DEEP)
        if not self.depth:
            self.closed.add(key)  # It cannot mention the index of an all(...).
        return x

    def stop(self, large):
        """Leave a question to the ordinary rules if it takes too long to write down."""
        if large:
            raise Failure("unknown", "the bits of a word depend on too many others")

    def given(self, test, start=None):
        """The word whose bit k is on exactly if test(k) holds."""
        return self.note(super().given(test), "given", test, start)

    def variable(self, name):
        ops = self.ops
        if self.check.program.replaying:
            source = ops.Array(name, ops.IntSort(), ops.IntSort())
            x = self.given(lambda k: source[k] > 0)
        else:
            source = ops.Function(name, ops.IntSort(), ops.BoolSort())
            x = self.given(source)
        self.sources[self.key(x)] = source
        return x

    def derive(self, result, lo, hi, op, x, *more):
        words = (x,) if op in SHIFTS else (x, *more)
        if ((lo, hi) == (0, FULL) and result is not x and not self.ops.is_int_value(result)
                and all(self.word(part) for part in words)):
            self.note(result, op, x, *more)
        return result

    def shift(self, op, x, n, lo, hi):
        return self.derive(super().shift(op, x, n, lo, hi), lo, hi, op, x, n)

    def expand(self, op, x, y, lo, hi):
        return self.derive(super().expand(op, x, y, lo, hi), lo, hi, op, x, *(() if op == "~" else (y,)))

    def minus(self, x, n, value, lo, hi):
        if n != 1 or (lo, hi) != (0, FULL) or not self.word(x):
            return value
        # Wherever the program goes on after x-1, x is not 0 and wrapping around changes nothing.
        return self.note((x-1) % (FULL+1), "-", x)

    def combine(self, op, x, y, lo, hi):
        if op == "&" and (lo, hi) == (0, FULL):
            for a, b in ((x, y), (y, x)):
                if self.ops.is_int_value(b) and b.as_long() == 1 and not self.ops.is_int_value(a) and self.word(a):
                    # x & 1 is bit 0 of x. Together with a shift, this is how a program reads bit k.
                    return self.ops.If(self.bit(a, None, 0), self.ops.IntVal(1), self.ops.IntVal(0))
        return super().combine(op, x, y, lo, hi)

    # Where a bit comes from. Its position is a term p plus a literal d, or just d if p is None.

    def place(self, p, d):
        if p is None:
            return self.ops.IntVal(d)
        return p if not d else p+d if d > 0 else p-(-d)

    def bit(self, x, p, d=0):
        if self.ops.is_int_value(x):
            return self.literal(x.as_long(), p, d)
        key = self.key(x), None if p is None else self.key(p), d
        if key not in self.found:
            self.stop(len(self.found) >= BITS)
            self.keep.append(p)
            self.found[key] = self.find(p, d, *self.made[key[0]])
        return self.found[key]

    def find(self, p, d, op, *parts):
        ops, at = self.ops, self.place(p, d)
        if op == "given":
            return parts[0](at)
        if op in SHIFTS:
            return self.moved(p, d, op, *parts)
        if op == "if":
            return ops.If(parts[0], self.bit(parts[1], p, d), self.bit(parts[2], p, d))
        bits = [self.bit(part, p, d) for part in parts]
        if op == "|":
            return ops.Or(*bits)
        if op == "&":
            return ops.And(*bits)
        if op == "^":
            return bits[0] != bits[1]
        if op == "~":
            return ops.Not(*bits)
        # x-%1 turns the lowest bit of x off and every bit below it on. If x is 0 that is all 64.
        low = self.low(*parts)
        return ops.Or(at < low, ops.And(at > low, *bits))

    def moved(self, p, d, op, x, n):
        """x<<n moves bit p-n to p, and x>>n moves bit p+n to p. The other places are off."""
        ops, up, safe = self.ops, op == "<<", ()
        q, e = p, d
        if ops.is_int_value(n):
            e = d-n.as_long() if up else d+n.as_long()
        else:
            q = (0-n if up else n) if p is None else p-n if up else p+n
            safe = 0 <= n,
        if q is None:
            return self.bit(x, q, e) if 0 <= e < WIDTH else ops.BoolVal(False)
        return ops.And(*safe, self.place(p, d) >= n if up else self.place(q, e) < WIDTH, self.bit(x, q, e))

    def literal(self, n, p, d):
        """The runs of bits that are on in a literal."""
        ops = self.ops
        if p is None:
            return ops.BoolVal(bool(n >> d & 1))
        at, runs, k = self.place(p, d), [], 0
        while n >> k:
            start = k
            while n >> k & 1:
                k += 1
            if k > start:
                runs.append(at == start if k == start+1 else ops.And(start <= at, at < k))
            k += 1
        return ops.Or(*runs) if runs else ops.BoolVal(False)

    # What a program can ask about a whole word.

    def low(self, x):
        ops = self.ops
        if ops.is_int_value(x) or not self.word(x):
            return super().low(x)
        key = self.key(x)
        op, *parts = self.made[key]
        if op == "<<" and ops.is_int_value(parts[0]) and parts[0].as_long() == 1:
            return ops.If(ops.And(0 <= parts[1], parts[1] < WIDTH), parts[1], ops.IntVal(WIDTH))
        if key not in self.lowest:
            if op == "if":
                self.lowest[key] = ops.If(parts[0], self.low(parts[1]), self.low(parts[2]))
            elif key in self.closed and not self.spelled:
                self.check.serial += 1
                low = self.lowest[key] = ops.Int(f"lowest{self.check.serial}")
                i, k = self.position(x)
                # For every word, exactly one number meets these.
                self.check.add(0 <= low, low <= WIDTH, ops.Implies(low < WIDTH, self.bit(x, low)),
                               ops.ForAll(i, ops.Implies(ops.And(0 <= k, k < low), ops.Not(self.bit(x, k)))))
            else:
                # The word can depend on the index of an all(...), so a constant cannot stand for this.
                self.lowest[key] = self.first([self.bit(x, None, k) for k in range(WIDTH)])
        return self.lowest[key]

    def compare(self, test, x, y):
        if test not in (operator.eq, operator.ne) or not self.ops.is_int(x) or not (self.word(x) and self.word(y)):
            return super().compare(test, x, y)
        same = self.equal(x, y)
        return same if test is operator.eq else self.ops.Not(same)

    def equal(self, x, y):
        """Two words are equal exactly if they have the same bits."""
        ops = self.ops
        if ops.is_int_value(x):
            if ops.is_int_value(y):
                return ops.BoolVal(x.as_long() == y.as_long())
            x, y = y, x
        key = self.key(x), self.key(y)
        if key not in self.same:
            self.keep.append(y)
            self.same[key] = self.alike(x, y, *self.made[key[0]])
        return self.same[key]

    def alike(self, x, y, op, *parts):
        ops = self.ops
        if op == "if":
            test, yes, no = parts[0], self.equal(parts[1], y), self.equal(parts[2], y)
            if ops.is_true(yes) and ops.is_false(no):
                return test
            return ops.Not(test) if ops.is_false(yes) and ops.is_true(no) else ops.If(test, yes, no)
        empty = ops.is_int_value(y) and not y.as_long()

        def same(*at):
            return ops.Not(self.bit(x, *at)) if empty else self.bit(x, *at) == self.bit(y, *at)
        if self.spelled:
            return ops.And(*[same(None, k) for k in range(WIDTH)])
        i, k = self.position(x)
        claim = ops.ForAll(i, ops.Implies(ops.And(0 <= k, k < WIDTH), same(k)))
        self.claims.append((claim, x == y))
        return claim

    def reading(self, model, complete=False):
        return model if self.check.program.replaying else Reading(self.ops, model, self.claims, complete)

    def assign(self, model, x, value):
        source = self.sources.get(self.key(x))
        if source is None:
            return super().assign(model, x, value)
        n = value.as_long()
        if self.check.program.replaying:
            from .local_witness import Computed
            return model.update_value(source, Computed(lambda k: int(0 <= k < WIDTH and n >> k & 1)))
        solver = self.ops.Solver()  # Only a solver can write down the values of a function.
        solver.add(*(source(k) == bool(n >> k & 1) for k in range(WIDTH)))
        solver.check()
        model.update_value(source, solver.model()[source])

    def position(self, x):
        """An index i for a claim about every bit of x, and the bit k of x that it means.

        Z3 uses such a claim at each i that names a cell somewhere else. So i
        is the index of a cell in the text or word that the bits come from.
        """
        i = self.ops.Int("position")
        start = self.start(x)
        return i, i if start is None else i-start

    def start(self, x):
        """The index of the cell that bit 0 comes from. None stands for 0."""
        op, *parts = self.made[self.key(x)]
        if op == "given":
            return parts[1]
        word = next((part for part in self.origins(op, *parts) if not self.ops.is_int_value(part)), None)
        start = None if word is None else self.start(word)
        if op not in SHIFTS or word is None:
            return start
        n = parts[1]
        if op == "<<":
            return 0-n if start is None else start-n
        return n if start is None else start+n


class Spelled(Sets):
    """Write out every claim about up to 64 numbers.

    A solver can seldom show that a claim about every k has a counterexample.
    It can if the claim is a list of 64 simple ones. That takes more work.
    """
    spelled = True

    def __init__(self, check):
        super().__init__(check)
        check.solver.set(rlimit=LONGER)

    def listed(self, i, start, end, claim):
        ops = self.ops
        if ops.is_int_value(start) and ops.is_int_value(end):
            first, last = start.as_long(), end.as_long()
            if last-first <= WIDTH:
                return ops.And(*[ops.substitute(claim, (i, ops.IntVal(n))) for n in range(first, last)])
        return None


class Reading:
    """A failing case that compares two words by their values.

    Z3 may be unable to tell if a claim about all bits holds in its own model,
    for example if each bit asks whether a set contains some byte.
    """

    def __init__(self, ops, model, claims, complete):
        self.ops, self.model, self.claims, self.complete = ops, model, [], complete
        for claim, same in claims:
            # A word can depend on an earlier claim, as in `if a==0 {b} else {c}`.
            self.claims.append((claim, ops.substitute(same, *self.claims)))

    def __getattr__(self, name):
        return getattr(self.model, name)

    def eval(self, term, model_completion=False):
        return self.model.eval(self.ops.substitute(term, *self.claims), model_completion or self.complete)
