"""Exact bit operations expressed in integer and Boolean arithmetic.

For a signed word the top bit has negative weight. The other bits have
the same weights as in an unsigned word. A right shift is floor division
by a power of two, including for negative inputs.
"""

from itertools import zip_longest

if __package__:
    from . import output_logic, storage
    from .data_types import cases
    from .induction import PROOF_ONLY
else:
    import output_logic
    import storage
    from data_types import cases
    from induction import PROOF_ONLY

BINARY = {"&", "|", "^", "<<", ">>"}
SHIFTS = {"<<", ">>"}
WIDTH = 64  # mark_byte, mark_any and trailing_zeros work on a u64.
# No single type. An open expression can still take one from its context.
OPEN, SIGNED, UNKNOWN, MIXED = "", "-", "?", "!"
# What the compiler gives a literal that nothing else decides. Two types nearby decide nothing.
DEFAULTS = {OPEN: "usize", SIGNED: "i64", MIXED: UNKNOWN}
RESULTS = {"widen": "usize", "count_byte": "usize", "trailing_zeros": "usize",
           "concat": "Bytes", "byte": "Bytes", "decimal": "Bytes"}
ARGUMENTS = {"widen": ("u8",), "byte": ("u8",), "trailing_zeros": ("u64",), "decimal": (OPEN,),
             "contains": (OPEN, "u8"), "count_byte": (OPEN, "u8"), "starts_with": (OPEN, "usize"), "all": (OPEN, OPEN)}
SCOPES = {"block", "loop", "range_loop"}


def operation(node):
    return (node.kind == "complement" or
            node.kind == "binary" and node.args[1].text in BINARY)


def join(*types):
    """The one type of these operands. A literal or a generic constructor takes that of the others."""
    found = {*types} - {OPEN}
    if UNKNOWN in found:
        return UNKNOWN
    if len(found) > 1:
        found.discard(SIGNED)
    return OPEN if not found else found.pop() if len(found) == 1 else MIXED


class Types:
    """Give each bit operation in a contract the type that it would have in a body.

    The compiler leaves a contract as plain syntax. Settle its operations once, where they are
    written. A recursive call, a proof call or a guess about linked code then reads the same word
    as the first proof, whatever names and values it brings along.
    """

    def __init__(self, program, file, substitution=()):
        self.program = program
        self.file = file
        self.keys = {name: key for name, key, _ in substitution}
        self.known = {}

    def read(self, node, names):
        """The type of an expression, before its context has a say."""
        if id(node) not in self.known:
            self.known[id(node)] = self.infer(node, names)
        return self.known[id(node)]

    def infer(self, node, names):
        program, k, a = self.program, node.kind, node.args
        if k in ("number", "minus"):
            ty = OPEN if k == "number" else self.read(a[0], names)
            return SIGNED if k == "minus" and ty == OPEN else ty
        if k == "string":
            return "Bytes"
        if k == "complement" or k == "slice" or k == "binary" and a[1].text in SHIFTS:
            return self.read(a[0], names)
        if k in ("add", "sub", "binary", "branch"):
            return join(self.read(a[1 if k == "branch" else 0], names), self.read(a[-1], names))
        if k == "match":
            return join(*[self.read(arm.args[-1], inner) for arm, inner in self.arms(node, names)])
        if k in ("index", "slot_index"):
            ty = self.read(a[0], names)
            return "u8" if ty in ("Bytes", "ByteView") else storage.element(ty) or UNKNOWN
        if k in ("field", "project", "length"):
            name = a[1].text
            if a[0].kind == "NAME" and a[0].text not in names and name in ("min", "max"):
                return self.keys.get(a[0].text, a[0].text)
            field = program.records.get(self.read(a[0], names), {}).get(name)
            return field or ("usize" if name == "len" else UNKNOWN)
        if k in ("call", "proof_call") and (target := self.signature(node, names)):
            return target[1]
        if k not in ("NAME", "variable", "call"):
            return UNKNOWN
        head = a[0] if a else node
        name = head.args[0].text if head.kind == "type_apply" else head.text
        if k != "call" and name in names:
            return names[name]  # Only a function hides the operator or conversion that a call names.
        if k == "call" and name in ("old", "trunc_div", "trunc_rem"):
            return join(*[self.read(part, names) for part in a[1:]])
        if k == "call" and (name in program.bounds or name in RESULTS):
            return RESULTS.get(name, name)
        owner = program.constructors[self.file].get(name) or program.types.visible[self.file].get(name)
        if owner in program.unions or owner in program.records:
            return owner
        return OPEN if owner or name in ("None", "Some") or k == "variable" and node.text else UNKNOWN

    def signature(self, node, names):
        """The parameter and result types of a function that a contract calls."""
        if node.kind == "proof_call":
            fn = self.program.functions.get(node.text)
            return fn and ([ty for _, ty, _ in fn.params], fn.result)
        kind = self.program.static.types.get(names.get(node.args[0].text))
        return kind and (kind.params, kind.result)

    def arms(self, node, names):
        """The arms of a match, each with the names that it can use."""
        subject = node.args[0]
        payloads = cases(self.program, subject.ty or self.read(subject, names))
        for arm in node.args[1:]:
            yield arm, names if len(arm.args) == 2 else {**names, arm.args[1].text: payloads.get(arm.text) or UNKNOWN}

    def arguments(self, node, names, ty):
        """The types that the arguments of a call take from it."""
        program, head = self.program, node.args[0]
        name = head.args[0].text if head.kind == "type_apply" else head.text
        if target := self.signature(node, names):
            return target[0]
        if name in ("trunc_div", "trunc_rem"):
            return ty, ty
        if name in program.bounds or name in ARGUMENTS:
            return ARGUMENTS.get(name, (OPEN,))
        if ty in program.records:
            return program.records[ty].values()
        return (cases(program, ty).get(name) or UNKNOWN,)

    def settle(self, node, names, want=OPEN):
        """Store the type of each bit operation in its node. Pass a type on where the compiler does."""
        k, a = node.kind, node.args
        own = self.read(node, names) if a else UNKNOWN
        ty = join(own, want)
        if operation(node):
            # A typed operand keeps its own type. A literal takes one from its context.
            ty = own if own not in (OPEN, SIGNED) else DEFAULTS.get(ty, ty)
            object.__setattr__(node, "ty", ty)
            takes = (ty, OPEN, OPEN) if k == "binary" and a[1].text in SHIFTS else (ty,)*3
        elif k in ("add", "sub", "binary", "minus"):
            takes = (ty,)*3
        elif k == "compare":
            found = [self.read(part, names) if part.args else OPEN for part in a]
            takes = [join(*found[max(i-2, 0):i+3]) for i in range(len(a))]
        elif k == "branch":
            takes = OPEN, ty, ty
        elif k == "match":
            self.settle(a[0], names)
            for arm, inner in self.arms(node, names):
                self.settle(arm.args[-1], inner, ty)
            return
        elif k in ("call", "proof_call"):
            takes = [OPEN, *self.arguments(node, names, ty)]
            takes += [UNKNOWN]*(len(a)-len(takes))
        elif k in ("index", "slot_index", "slice"):
            takes = OPEN, "usize", "usize"
        elif k == "lambda":
            # Only all(lo,hi,|i| claim) has one. Its index counts like that of a for loop.
            self.settle(a[1], {**names, a[0].text: "usize"})
            return
        else:
            takes = ()
        for part, want in zip_longest(a, takes, fillvalue=OPEN):
            if part:
                self.settle(part, names, want)

    def body(self, node, names):
        """Find the proof steps in a body. The compiler has checked everything around them."""
        k, a = node.kind, node.args
        if k in PROOF_ONLY:
            self.settle(node, names)
            if k == "ghost":
                ty = self.read(a[1], names)
                names[a[0].text] = DEFAULTS.get(ty, ty)
        elif k in storage.BINDINGS:
            self.body(a[-1], names)
            names[a[0].text] = node.ty or a[-1].ty
        elif k == "match":
            self.body(a[0], names)
            for arm, inner in self.arms(node, names):
                self.body(arm.args[-1], inner.copy())
        else:
            names = {**names, a[0].text: "usize"} if k == "range_loop" else names.copy() if k in SCOPES else names
            for part in a:
                self.body(part, names)


def annotate(program):
    """Give every contract, record rule and proof step in a program its word types."""
    for fn in program.functions.values():
        types = Types(program, fn.file, fn.substitution)
        names = {name: ty if mode in ("values", "shared", "exclusive") else "0V"+ty for name, ty, mode in fn.params}
        types.body(fn.body, names.copy())
        names = {**dict.fromkeys(output_logic.STREAMS, "Bytes"), **names, "out": fn.result}
        for clause in fn.node.args[3:-1]:
            types.settle(clause, names)
    for ty, record in program.layouts.items():
        if record.invariant:
            Types(program, record.file).settle(record.invariant, program.records[ty])


def word_type(check, node):
    """The type of a bit operation, or an error that shows how to choose one."""
    if node.ty == MIXED:
        check.reject(node, "contract_type", "bitwise operands need the same integer type")
    if node.ty == UNKNOWN:
        part = node.args[0]
        text = check.program.sources[check.scope.file][part.start:part.end].decode()
        check.reject(node, "contract_type", f"the integer type of {text} is unclear here. Write the one you mean "
                     f"around it, as in u8({text})")
    if node.ty not in check.program.bounds:
        check.unsupported(node, "bitwise operation on a non-integer")
    return node.ty


def operand(check, value, ty, node, guard):
    """A logical operand must fit its selected word before bit extraction."""
    if guard is not None:
        valid = check.words.fits(value, *check.program.bounds[ty])
        check.prove(check.ops.Implies(guard, valid), node, "contract_range",
                    f"integer expression may be outside {ty}", outcome={"value": value})
    return value


class Words:
    """Build word expressions. Remember the bits of intermediate results."""

    sets = False  # See bit_sets.py.

    def __init__(self, ops):
        self.ops = ops
        self.comparison = getattr(ops, "comparison", None)
        self.known = {}
        self.tables = {}
        self.shared = {}
        self.used = False
        self.depth = 0  # The number of all(...) around the current expression.

    def fits(self, x, lo, hi):
        return self.ops.And(lo <= x, x <= hi)

    def compare(self, test, x, y):
        return self.comparison(test, x, y) if self.comparison else test(x, y)

    def listed(self, i, start, end, claim):
        """What all(start,end,|i| claim) means without a quantifier, or None to keep the quantifier."""
        return None

    def given(self, test, start=None):
        """The word whose bit k is on exactly if test(k) holds."""
        bits = tuple(test(self.ops.IntVal(k)) for k in range(WIDTH))
        total = self.ops.IntVal(0)
        for k, bit in enumerate(bits):
            total = total + self.ops.If(bit, self.ops.IntVal(1<<k), self.ops.IntVal(0))
        return self.remember(total, bits)

    def low(self, x):
        """The position of the lowest bit that is on in a u64, or 64."""
        if self.ops.is_int_value(x):
            n = x.as_long() % 2**WIDTH
            return self.ops.IntVal((n & -n).bit_length()-1 if n else WIDTH)
        return self.first(self.bits(x, WIDTH))

    def first(self, bits):
        result = self.ops.IntVal(len(bits))
        for k, bit in reversed([*enumerate(bits)]):
            result = self.ops.If(bit, self.ops.IntVal(k), result)
        return result

    def minus(self, x, n, value, lo, hi):
        """x-n in a body, after its range check, or x-%n."""
        return value

    def reading(self, model, complete=False):
        """What a counterexample can use to work out its values. A complete one has a value for every unknown."""
        return model

    def assign(self, model, x, value):
        """Give an unknown its value in a model that explains a failing case."""
        model.update_value(x, value)

    def bits(self, x, width):
        key = id(x), width
        if key not in self.known:
            if self.ops.is_int_value(x):
                items = tuple(self.ops.BoolVal(bool(x.as_long() & (1<<k))) for k in range(width))
            else:
                items = tuple((x / (1<<k)) % 2 == 1 for k in range(width))
            self.known[key] = (x, items)
        return self.known[key][1]

    def remember(self, x, bits):
        # Keep x alive so a later expression cannot reuse its identity.
        self.known[id(x), len(bits)] = (x, bits)
        return x

    def constant(self, n, lo, hi):
        return self.ops.IntVal(lo + (n-lo) % (hi-lo+1))

    def shift(self, op, x, n, lo, hi):
        width = (hi-lo).bit_length()

        def by(k):
            # Invalid shifts have their own obligation. Their expression
            # must still be total on a branch that does not execute.
            if not 0 <= k < width:
                return self.ops.IntVal(0)
            if k == 0:
                return x
            if self.ops.is_int_value(x):
                value = x.as_long()
                return self.constant(value << k if op == "<<" else value >> k, lo, hi)
            if op == ">>":
                return x / (1<<k)
            return lo + (x*(1<<k)-lo) % (1<<width)

        if self.ops.is_int_value(n):
            return by(n.as_long())
        result = self.ops.IntVal(0)
        for k in reversed(range(width)):
            result = self.ops.If(n==k, by(k), result)
        if op == "<<" and self.ops.is_int_value(x) and x.as_long() == 1:
            self.remember(result, tuple(n==k for k in range(width)))
        return result

    def masked(self, x, mask, width, signed):
        """Extract one run of adjacent set bits at a time."""
        result = self.ops.IntVal(0)
        while mask:
            start = (mask & -mask).bit_length()-1
            run = mask >> start
            length = (run ^ (run+1)).bit_length()-1
            part = x if not start else x / (1<<start)
            if not (signed and start+length == width):
                part = part % (1<<length)
            result = result + part*(1<<start)
            mask -= ((1<<length)-1) << start
        return result

    def pointwise(self, op, x, y, lo, hi):
        """Try a small truth table before expanding the integer expression.

        These four operations treat each bit independently. Assign every
        source word either zero or all ones. At any one position the rows
        then cover every assignment of that bit, even with literal masks.
        A shift or ordinary arithmetic starts a new source word.
        """
        mask = hi-lo

        def table(value):
            if value is None:
                return (), (0,)
            if self.ops.is_int_value(value):
                return (), (value.as_long() & mask,)
            saved = self.tables.get((id(value), lo, hi))
            return saved[1:] if saved else ((value,), (0, mask))

        left, right = table(x), table(y)
        inputs = {id(v):v for v in (*left[0], *right[0])}
        if len(inputs) > 6:
            return self.expand(op, x, y, lo, hi)
        # Give each live input the same column on either side of an
        # identity. Only the truth table uses this order. Expand the first
        # expression in source order, so saved proofs keep the same terms.
        names = tuple(sorted(inputs))
        positions = {key: i for i, key in enumerate(names)}
        count = 1 << len(names)

        def extend(form):
            names, values = form
            places = [positions[id(v)] for v in names]
            return tuple(values[sum(((i >> p)&1)<<j for j,p in enumerate(places))] for i in range(count))

        a, b = extend(left), extend(right)
        if op == "~":
            rows = tuple(mask ^ v for v in a)
        elif op == "&":
            rows = tuple(u & v for u,v in zip(a,b,strict=True))
        elif op == "|":
            rows = tuple(u | v for u,v in zip(a,b,strict=True))
        elif op == "^":
            rows = tuple(u ^ v for u,v in zip(a,b,strict=True))
        else:
            raise ValueError("unknown pointwise bit operation")
        if len(set(rows)) == 1:
            return self.constant(rows[0], lo, hi)
        if rows == a:
            return x
        if rows == b:
            return y
        for j, name in enumerate(names):
            if all(row == (mask if i & (1<<j) else 0) for i,row in enumerate(rows)):
                return inputs[name]
        key = lo, hi, names, rows
        if key not in self.shared:
            result = self.expand(op, x, y, lo, hi)
            # Keep the inputs alive for as long as their identities are keys.
            self.tables[id(result), lo, hi] = result, tuple(inputs[name] for name in names), rows
            self.shared[key] = result
        return self.shared[key]

    def combine(self, op, x, y, lo, hi):
        self.used = True
        if op in SHIFTS:
            return self.shift(op, x, y, lo, hi)
        return self.pointwise(op, x, y, lo, hi)

    def expand(self, op, x, y, lo, hi):
        width = (hi-lo).bit_length()
        ops = self.ops
        if op == "~":
            return self.remember((lo+hi)-x, tuple(ops.Not(bit) for bit in self.bits(x,width)))
        if ops.is_int_value(x):
            x, y = y, x
        if ops.is_int_value(y):
            n = y.as_long()
            mask = n % (1<<width)
            if mask.bit_count() > width//2:
                both = x-self.masked(x, (1<<width)-1-mask, width, lo<0)
            else:
                both = self.masked(x, mask, width, lo<0)
            if op == "&":
                return both
            # x+y is xor plus twice the common bits, also with sign extension.
            return x+y-both*(1 if op == "|" else 2)
        result = ops.IntVal(0)
        bits = []
        for i, (a,b) in enumerate(zip(self.bits(x,width), self.bits(y,width), strict=True)):
            bit = ops.And(a,b) if op == "&" else ops.Or(a,b) if op == "|" else a!=b
            weight = -(1<<i) if lo<0 and i==width-1 else 1<<i
            result = result + ops.If(bit, weight, 0)
            bits.append(bit)
        return self.remember(result, tuple(bits))


def small_witness(ops, solver, assumptions):
    """Try concrete words against all facts after an inconclusive search.

    A small model can demonstrate that a contract constrains its output
    or that an operation fails. It can never rule out a counterexample.
    """
    goal = ops.And(*solver.assertions(), *assumptions)
    seen = set()
    pending = [goal]
    symbols = []
    while pending:
        term = pending.pop()
        if term.get_id() in seen:
            continue
        seen.add(term.get_id())
        if len(seen) > 4096 or len(symbols) > 32 or not ops.is_app(term):
            return None
        if term.decl().kind() == ops.Z3_OP_UNINTERPRETED:
            if term.num_args() or not (ops.is_int(term) or ops.is_bool(term)):
                return None
            symbols.append(term)
        pending.extend(term.children())

    for default, alternate in ((0,1), (1,0), (1,2), (0,-1)):
        for flip in range(-1,len(symbols)):
            model = ops.Model(ctx=goal.ctx)
            for j, term in enumerate(symbols):
                value = alternate if j == flip else default
                model.update_value(term, ops.IntVal(value, goal.ctx) if ops.is_int(term)
                                   else ops.BoolVal(bool(value), goal.ctx))
            if ops.is_true(model.eval(goal, model_completion=True)):
                return model
    return None
