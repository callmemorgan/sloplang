"""Let a contract name the value that a recursive function computes.

The body is the definition. A call becomes one read of an unknown array, the
table of that function for the contents of its slices. The index holds every
number that the call takes. A cell means what the function returns there if the
call is allowed, and any value of the result type elsewhere. The proof of the
body shows that the function ends, so exactly one function fits that meaning.

Each fact below holds for that function and has the domain of every call in it
as its condition. So a refutation stays right. An example is different, since
an unknown array can hold any value. Examples work every call out in full.
"""

from contextlib import contextmanager
from dataclasses import dataclass, replace

if __package__:
    from . import contracts, proof_calls, replay_terms, storage
    from .induction import components, preorder
else:
    import contracts
    import proof_calls
    import replay_terms
    import storage
    from induction import components, preorder


# A body made of these is one value. Anything else gets a reason from REASONS.
VALUES = {"NAME", "NUMBER", "CMP", "OP", "number", "yes", "no", "variable", "minus", "complement", "negate", "add",
          "sub", "binary", "both", "either", "compare", "branch", "index", "slice", "length", "field", "call",
          "block", "return", "bind", "typed_bind", "match", "arm", "alternatives"}
REASONS = {"loop": "a loop", "range_loop": "a loop", "mutable": "a variable that changes",
           "typed_mutable": "a variable that changes", "assign": "a write", "store": "a write", "borrow_mut": "a write",
           "method": "a vector operation", "prove": "a proof step", "ghost": "a proof step", "string": "a string",
           "indirect_call": "a call of a stored function", "function_ref": "a stored function",
           "project": "a record", "try": "a ? operator"}
MAX_TABLES = 64
CHAIN = 16  # How far to follow calls whose numbers are all known
# Work a call out for at most this many steps. Smaller inputs are easier to find and to read.
SHORT, LONG = (1, 4), (8, 16)
FEW = 256  # A limit below this is no useful advice.
WIDE = 64  # Longest list and largest count to run for a message
UNCONFIRMED = "cannot prove this, but found no real case against it. "


@dataclass
class Definition:
    fn: object
    problem: tuple | None = None    # A node and why its body cannot be a definition
    count: str | None = None        # The parameter that counts down. For a slice it is the length.
    sized: frozenset = frozenset()  # Slices whose length the value can depend on
    steps: tuple | None = None      # Lowest and highest base value, then the least and most that one step adds
    growth: tuple | None = None     # What one step from n-1 to n adds, once that is proved
    framed: bool = False            # Only the first n cells matter, once that is proved
    program: object = None          # Its own program, if a check compares two versions

    @property
    def slices(self):
        return [name for name, ty, mode in self.fn.params if mode == "borrowed" or ty == "Bytes"]

    def at(self, actual):
        value = actual[self.count]
        return value.length if self.count in self.slices else value

    def shorter(self, actual, n):
        value = actual[self.count]
        return {**actual, self.count: replace(value, length=n) if self.count in self.slices else n}


def every(node):
    """All parts of a tree, including the claims that preorder skips."""
    yield node
    for part in node.args:
        yield from every(part)


def calls(node):
    return [part for part in every(node) if part.kind == "proof_call"]


def named(node):
    return node.args[0].text if node.kind == "variable" else None


def length_of(node):
    return node.args[0].text if (node.kind in ("length", "field") and node.args[0].kind == "NAME"
                                 and node.args[1].text == "len") else None


# Which functions are definitions, and what their bodies look like.

def find(program):
    """Recursive functions that a contract names and only their own body can define."""
    functions, runtime = program.functions, program.runtime_calls
    groups = {name: group for group in components(runtime) for name in group}
    found = {}
    todo = sorted({site.text for sites in program.equations.sites.values() for site in sites} & functions.keys())
    while todo:
        symbol = todo.pop()
        fn = functions[symbol]
        if (symbol in found or symbol not in runtime[symbol] and len(groups[symbol]) == 1 or fn.result == "Unit"
                or symbol not in program.equations.header[symbol] and proof_calls.equation(fn) is not None):
            continue
        found[symbol] = describe(program, fn, groups[symbol])
        todo.extend(runtime[symbol])  # A body can use another definition.
    return found


def describe(program, fn, group):
    problem = obstacle(program, fn, group)
    if problem is not None:
        return Definition(fn, problem)
    measure = fn.measures[0].args[0]
    count = named(measure) or length_of(measure)
    d = Definition(fn, count=count if count in [name for name, _, _ in fn.params] else None)
    d.sized = frozenset(name for name in d.slices if reads_length(fn, name))
    d.steps = steps(program, fn)
    return d


def obstacle(program, fn, group):
    """The first part of a function that keeps its body from being a definition, with a reason."""
    name, head, params = fn.name, fn.node.args[0], [param for param, _, _ in fn.params]
    for site in (part for clause in fn.node.args[3:-1] for part in every(clause)):
        if site.kind == "proof_call" and site.text == fn.symbol:
            return site, (f"{name} cannot use itself in its own contract. Its body already says what it means, so "
                          "remove this clause. To promise more, write a lemma")
    why = ("is generic" if fn.template else "has effects" if fn.effects or program.output.used[fn.symbol] else
           "changes an argument" if any(mode in ("exclusive", "exclusive_slice") for _, _, mode in fn.params) else
           "takes something other than numbers, Bool, Bytes and slices of numbers" if any(
               ty not in (*program.bounds, "Bool", "Bytes") or mode not in ("values", "borrowed")
               for _, ty, mode in fn.params) else
           "returns something other than a number or a Bool" if fn.result not in (*program.bounds, "Bool") else None)
    if why:
        return head, f"a contract cannot use {name} yet, because it calls itself and {why}"
    if len(group) > 1:
        names = " and ".join(program.functions[s].name for s in group)
        return head, f"{names} define each other. Write one function that calls only itself"
    if not fn.measures:
        return head, (f"{name} calls itself and a contract uses it. Add decreases with the number that gets smaller, "
                      f"such as decreases {falling(program, fn)}")
    for part in every(fn.body):
        if part.kind not in VALUES:
            return part, (f"a contract uses {name}, which calls itself, so its body has to be one value. This body has "
                          f"{REASONS.get(part.kind, 'something else')}. Move it to a second function that promises "
                          f"out=={fn.base}(..)")
        if part.kind != "call" or converts(program, part):
            continue
        target = program.functions.get(part.args[0].text)
        if target is None:
            return part, f"the body of {name} calls {part.args[0].text}, which a contract cannot do"
        if target.result == "Unit":
            return part, f"the body of {name} calls {target.name}, which returns no value for the definition to use"
        if target is not fn and target.symbol not in program.runtime_calls[target.symbol] and proof_calls.equation(target) is None:
            return part, (f"a contract uses {name}, so {target.name} needs an ensures clause that says out==.. "
                          f"for the call in the body of {name}")
        for param, arg in zip(params, part.args[1:]) if target is fn else ():
            if arg.kind == "slice" and named_base(arg) == param and not zero(arg.args[1]):
                return arg, (f"{name} takes the first element off {param}. Take the last one off, as in "
                             f"{fn.base}({param}[0..{param}.len-1]). Then a loop from the front can prove it")
            if param in slice_names(fn) and named(arg) != param and not (
                    arg.kind == "slice" and named_base(arg) == param):
                return arg, f"{name} has to pass {param} on unchanged or without its end, as in {param}[0..{param}.len-1]"
    return None


def converts(program, call):
    """Does this call only give a number another type?"""
    return call.args[0].text in program.bounds or call.args[0].text == "widen"


def slice_names(fn):
    return [name for name, ty, mode in fn.params if mode == "borrowed" or ty == "Bytes"]


def named_base(node):
    base = node.args[0]
    return base.text if base.kind == "NAME" else named(base)


def zero(node):
    return node.kind == "number" and int(node.args[0].text) == 0


def falling(program, fn):
    """A guess at the number that counts down, for a message."""
    for part in preorder(fn.body):
        if part.kind == "call" and part.args[0].text == fn.symbol:
            for (name, ty, _), arg in zip(fn.params, part.args[1:]):
                if named(arg) != name:
                    return name if ty in program.bounds and arg.kind != "slice" else f"{name}.len"
    return "n"


def reads_length(fn, name):
    """Can the value depend on where this slice ends?

    Reading a cell and passing the whole slice to itself say nothing about its end.
    """
    place = [param for param, _, _ in fn.params].index(name)

    def visit(node):
        parts = node.args
        if node.kind == "index" and named_base(node) == name:
            parts = parts[1:]
        elif node.kind == "call" and node.args[0].text == fn.symbol and named(node.args[1+place]) == name:
            parts = (*parts[1:1+place], *parts[2+place:])
        elif node.kind == "NAME" and node.text == name:
            return True
        return any(visit(part) for part in parts)

    return visit(fn.body)


def limits(fn):
    """Each clause such as n<=100 in requires, as a name, an operator and a number."""
    todo, turned = [clause.args[0] for clause in fn.pre], {"<": ">", ">": "<", "<=": ">=", ">=": "<="}
    while todo:
        node = todo.pop()
        if node.kind == "both":
            todo += node.args
        for a, op, b in zip(node.args[::2], node.args[1::2], node.args[2::2]) if node.kind == "compare" else ():
            if named(a) and op.text in turned and b.kind == "number":
                yield named(a), op.text, int(b.args[0].text)
            elif a.kind == "number" and op.text in turned and named(b):
                yield named(b), turned[op.text], int(a.args[0].text)


def steps(program, fn):
    """Read off how much one step can add to the result of the inner call.

    This is only a guess. The proof of the body has to establish the bound that follows from it.
    """
    least, most = program.bounds.get(fn.result, (0, 0))
    ranges = {name: (0, *program.bounds[ty]) for name, ty, _ in fn.params if ty in program.bounds}
    for name, op, limit in limits(fn):
        if name in ranges:
            times, lo, hi = ranges[name]
            ranges[name] = times, max(lo, limit+(op == ">")) if op[0] == ">" else lo, min(
                hi, limit-(op == "<")) if op[0] == "<" else hi

    def value(node, env):
        """How often the inner call counts, and the range of everything else."""
        rows = leaves(node, env)
        if len({times for times, _, _ in rows}) != 1:
            raise ValueError
        return rows[0][0], min(lo for _, lo, _ in rows), max(hi for _, _, hi in rows)

    def leaves(node, env):
        k, a = node.kind, node.args
        if k == "branch" and len(a) == 3:
            return leaves(a[1], env)+leaves(a[2], env)
        if k == "block":
            env, rows = dict(env), []
            for part in a[:-1]:
                if part.kind in ("bind", "typed_bind"):
                    env[part.args[0].text] = value(part.args[-1], env)
                elif part.kind == "branch" and len(part.args) == 2:
                    rows += leaves(part.args[1], env)  # Only a return can stand here.
                else:
                    raise ValueError
            return rows+leaves(a[-1], env)
        if k == "return":
            return leaves(a[0], env)
        return [plain(node, env)]

    def plain(node, env):
        k, a = node.kind, node.args
        if k == "number":
            return 0, int(a[0].text), int(a[0].text)
        if k == "variable" and a[0].text in env:
            return env[a[0].text]
        if k == "call" and a[0].text == fn.symbol:
            return 1, 0, 0
        if k == "call" and converts(program, node):
            return value(a[1], env)
        if k == "minus":
            times, lo, hi = value(a[0], env)
            return -times, -hi, -lo
        op = {"add": "+", "sub": "-"}.get(k) or (a[1].text if k == "binary" else None)
        if op in ("+", "-", "+|", "-|"):
            (s, lo, hi), (t, low, high) = value(a[0], env), value(a[-1], env)
            if op[0] == "-":
                t, low, high = -t, -high, -low
            # A sum that stops at a limit moves less, but never the other way.
            return (s+t, lo+low, hi+high) if len(op) == 1 else (s+t, min(0, lo+low), max(0, hi+high))
        if op == "*":
            (s, *left), (t, *right) = value(a[0], env), value(a[-1], env)
            if s == t == 0:
                found = [x*y for x in left for y in right]
                return 0, min(found), max(found)
        if op == "%" and a[2].kind == "number" and not zero(a[2]):
            last = int(a[2].args[0].text)-1
            return 0, -last if node.ty.startswith("i") else 0, last
        if node.ty in program.bounds:
            # Nothing else is known, but the inner call must not hide in here.
            if any(part.kind == "call" and part.args[0].text == fn.symbol for part in preorder(node)):
                raise ValueError
            return 0, *program.bounds[node.ty]
        raise ValueError

    try:
        rows = leaves(fn.body, ranges)
    except ValueError:
        return None
    base, inner = [row[1:] for row in rows if row[0] == 0], [row[1:] for row in rows if row[0] == 1]
    if (fn.result == "Bool" or not base or len(base)+len(inner) != len(rows) or
            any(hi-lo > most-least for lo, hi in base+inner)):
        return None  # A step that can already leave the type says nothing.
    lows, highs = [lo for lo, _ in inner] or [0], [hi for _, hi in inner] or [0]
    return min(lo for lo, _ in base), max(hi for _, hi in base), min(lows), max(highs)


def advice(program, d, node):
    """How to keep the numbers of a definition inside their type."""
    lo, hi = program.bounds[node.ty]
    op = node.args[1].text if node.kind == "binary" else {"add": "+", "sub": "-"}.get(node.kind)
    if op not in ("+", "-", "*"):
        return ""
    if d.steps is not None and node.ty == d.fn.result:
        low, high, down, up = d.steps
        most = min((hi-high)//up if up > 0 else hi, (low-lo)//-down if down < 0 else hi)
        rank = program.source(d.fn, d.fn.measures[0]).removeprefix("decreases").strip()
        if FEW <= most < program.bounds["usize"][1]:
            return (f". {d.fn.name} fits {node.ty} while {rank}<={most}. Add requires {rank}<={most} or a smaller limit. "
                    f"If the result may stop at {hi}, write {op}| here and in the code that computes it")
        if most < FEW and hi < program.bounds["u64"][1]:
            return f". Give {d.fn.name} a wider result type such as {'i64' if lo < 0 else 'u64'}"
    return (". If the result has a limit, promise it, as in ensures out<=100*n. If it may stop at "
            f"{hi if op != '-' else lo}, write {op}| here and in the code that computes it")


def uses(program, node):
    """Does the meaning of this clause depend on a definition, also through another function?"""
    if not program.definitions:
        return False
    equations, seen, todo = program.equations, set(), [node]
    while todo:
        for part in every(todo.pop()):
            names = ([part.text] if part.kind == "proof_call" else
                     [site.text for site in equations.choices[id(part)][1]] if id(part) in equations.choices else ())
            for name in names:
                if name in program.definitions:
                    return True
                if name not in seen and name in equations.values:
                    seen.add(name)
                    todo.append(equations.values[name])
    return False


# The facts about the calls of one function body.

class Tables:
    def __init__(self, check):
        self.check = check
        self.arrays = {}
        self.known = set()
        self.kept = {}
        self.calls = []       # Every call that got its facts, with its cell
        self.local = []       # Facts about the arbitrary index of the claim at hand
        self.passing = set()  # The keys of those facts
        self.broad = []       # Facts about every index of a known all(..), and whether each is a local one
        self.binders = {}     # Each index of all(..), and whether it stands for one arbitrary number
        self.open = []        # Definitions whose bodies are being read
        self.quiet = 0
        self.depth = 0
        self.ahead = False    # One step ahead is enough
        self.elements = {}    # The element type of each array of unknown contents
        self.starts = set()   # Names for the start of a whole parameter, which is 0
        self.applied = {}     # The arguments of each call in a contract
        self.heads = None     # Calls in the invariants at the start of a round
        self.spare = set()    # The unknowns in an outcome that no claim is about
        self.limit = None     # Only for examples, like the next one
        self.small = []       # The conditions that keep the input small

    # Terms, in one spelling for both builders.

    def parts(self, term):
        if self.check.program.replaying:
            return {"array_if": "if"}.get(term.op, term.op), term.args
        ops = self.check.ops
        if ops.is_var(term):
            return "bound", ()
        if not ops.is_app(term):
            return "lambda", (None, term.body())
        kind, args = term.decl().kind(), term.children()
        if kind == ops.Z3_OP_UNINTERPRETED and not args:
            return ("array" if ops.is_array(term) else "Int"), (str(term.decl().name()),)
        if kind == ops.Z3_OP_SELECT and self.parts(args[0])[0] == "array":
            return "read", (self.parts(args[0])[1][0], args[1])
        names = {ops.Z3_OP_ADD: "+", ops.Z3_OP_SUB: "-", ops.Z3_OP_UMINUS: "neg", ops.Z3_OP_MUL: "*",
                 ops.Z3_OP_ITE: "if", ops.Z3_OP_STORE: "store", ops.Z3_OP_CONST_ARRAY: "fill", ops.Z3_OP_SELECT: "select"}
        return names.get(kind), args

    def key(self, term):
        """Equal terms have equal keys. Keep each term, or a later one could get its identity."""
        if not self.check.program.replaying:
            self.kept[term.get_id()] = term
            return term.get_id()
        if id(term) not in self.kept:
            root = term[0] if isinstance(term, replay_terms.Array) else term
            self.kept[id(term)] = term, tuple(replay_terms.encode_value(root))
        return self.kept[id(term)][1]

    def linear(self, term):
        """The unknowns of a sum with their factors, in order of appearance, and its constant."""
        ops, found, constant = self.check.ops, {}, 0

        def visit(item, factor):
            nonlocal constant
            if ops.is_int_value(item):
                constant += factor*item.as_long()
                return
            op, args = self.parts(item)
            if op in ("+", "-", "neg"):
                visit(args[0], -factor if op == "neg" else factor)
                for part in args[1:]:
                    visit(part, factor if op == "+" else -factor)
            elif op == "*" and len(args) == 2 and any(ops.is_int_value(a) for a in args):
                number, other = args if ops.is_int_value(args[0]) else args[::-1]
                visit(other, factor*number.as_long())
            elif op != "Int" or args[0] not in self.starts:
                key = self.key(item)
                found[key] = item, found.get(key, (item, 0))[1]+factor

        visit(term, 1)
        return {key: pair for key, pair in found.items() if pair[1]}, constant

    def form(self, term):
        """The same for i and i+1-1, so that one place in a table has one name."""
        found, constant = self.linear(term)
        return tuple(sorted((key, factor) for key, (_, factor) in found.items())), constant

    def normal(self, term):
        found, constant = self.linear(term)
        result = None
        for item, factor in found.values():
            part = item if factor == 1 else item*factor
            result = part if result is None else result+part
        if result is None:
            return self.check.ops.IntVal(constant)
        return result+constant if constant > 0 else result-(-constant) if constant < 0 else result

    def unknowns(self, terms):
        """The names of all unknown values in these terms."""
        todo, seen = list(terms), set()
        while todo:
            term = todo.pop()
            place = id(term) if self.check.program.replaying else self.key(term)
            if place in seen:
                continue
            seen.add(place)
            op, args = self.parts(term)
            if op in ("Int", "Bool", "array", "read"):
                yield args[0]
            todo.extend(arg for arg in args if arg is not None and not isinstance(arg, (str, int)))

    def mentions(self, terms, names):
        """Does one of these terms depend on one of these unknowns?"""
        return bool(names) and any(name in names for name in self.unknowns(terms))

    def terms(self, actual):
        for value in actual.values():
            if not hasattr(value, "data"):
                yield value
                continue
            yield from value.data.leaves() if isinstance(value.data, storage.Columns) else (value.data,)
            yield value.start
            yield value.length

    # Reads.

    def value(self, d, actual, *, unfold=True):
        """The value of a call. Its facts join the proof, unless the index of an all(..) stays open."""
        with self.inside(d):
            return self.choose(d, {name: self.trim(value) for name, value in actual.items()}, unfold)

    @contextmanager
    def inside(self, d):
        """Read the parts of a definition. A comparison of two versions can stand in the other one."""
        check = self.check
        # A fact is no claim to prove. An all(..) in it speaks about every index.
        polarity, check.polarity = check.polarity, None
        program, check.program = check.program, d.program or check.program
        try:
            yield
        finally:
            check.polarity, check.program = polarity, program

    def trim(self, value):
        if hasattr(value, "data"):
            return replace(value, start=self.normal(value.start), length=self.normal(value.length), reads=[],
                           parts=(), literal=None, encoding=None)
        return self.normal(value) if self.check.ops.is_int(value) else value

    def choose(self, d, actual, unfold):
        """After an if, a list is the first one or the second one. Each side has its own table."""
        for name in d.slices:
            op, args = self.parts(actual[name].data)
            if op == "if":
                test = args[0]
                yes, no = (self.choose(d, self.given(actual, self.key(test), side), unfold) for side in (1, 2))
                return self.check.ops.If(test, yes, no)
        return self.read(d, actual, unfold)

    def given(self, actual, test, side):
        """The arguments once we know how this test came out."""
        def pick(term):
            op, args = self.parts(term)
            return pick(args[side]) if op == "if" and self.key(args[0]) == test else term

        def number(term):
            found, constant = self.linear(term)
            result = self.check.ops.IntVal(constant)
            for item, factor in found.values():
                result = result+pick(item)*factor
            return self.normal(result)

        def settle(value):
            if hasattr(value, "data"):
                return replace(value, data=pick(value.data), start=number(value.start), length=number(value.length))
            return number(value) if self.check.ops.is_int(value) else pick(value)

        return {name: settle(value) for name, value in actual.items()}

    def numbers(self, d, actual):
        """Every number that the value depends on, with its type. The one that counts down comes first."""
        found = {}
        for name, ty, mode in d.fn.params:
            if name in d.slices:
                if name == d.count or name in d.sized:
                    found[name] = "usize", actual[name].length
            else:
                found[name] = ty, self.check.ops.If(actual[name], 1, 0) if ty == "Bool" else actual[name]
        first = [found.pop(d.count)] if d.count is not None else []
        return first+list(found.values())

    def index(self, d, actual):
        """One number for all of them. Each has the full width of its type, so no two lists share a cell."""
        index = None
        for ty, term in self.numbers(d, actual):
            lo, hi = self.check.program.bounds.get(ty, (0, 1))
            index = term if index is None else index*(hi-lo+1)+(term-lo if lo else term)
        return self.normal(index) if index is not None else self.check.ops.IntVal(0)

    def table(self, d, actual):
        check, ops = self.check, self.check.ops
        slices = [actual[name] for name in d.slices]
        if self.mentions([term for view in slices for term in (view.data, view.start)], self.binders):
            # One table for all indices would claim that their values are equal.
            check.unsupported(check.fn.node, f"{d.fn.name} of a slice that starts at an index of all(..)")
        name = d.fn.symbol, *((self.key(view.data), self.form(view.start)) for view in slices)
        if name not in self.arrays:
            if len(self.arrays) >= MAX_TABLES:
                check.reject(check.fn.node, "proof_limit", "too many different uses of recursive functions")
            array = ops.Array(f"{d.fn.symbol}@{len(self.arrays)}", ops.IntSort(), ops.IntSort())
            self.arrays[name] = array
            if d.fn.result != "Bool":
                cell = ops.Int("cell")
                lo, hi = check.program.bounds[d.fn.result]
                check.add(ops.ForAll(cell, ops.And(lo <= array[cell], array[cell] <= hi)))
        return name, self.arrays[name]

    def read(self, d, actual, unfold):
        name, array = self.table(d, actual)
        cell = array[self.index(d, actual)]
        if unfold and not self.quiet and (d.fn.symbol not in self.open or
                                          len(self.open) < CHAIN and self.constant(d, actual)):
            self.explain(d, actual, name, array)
        return cell != 0 if d.fn.result == "Bool" else cell

    def constant(self, d, actual):
        """A call such as fib(9) inside the body of fib(10). It is worth going on until nothing is left to call."""
        def fixed(ty, term):
            found, value = self.form(term)
            lo, hi = self.check.program.bounds.get(ty, (0, 1))
            return not found and lo <= value <= hi

        numbers = self.numbers(d, actual)
        return bool(numbers) and all(fixed(ty, term) for ty, term in numbers)

    def cell(self, d, actual):
        """The value of a call without any new facts about it."""
        self.quiet += 1
        try:
            return self.value(d, actual)
        finally:
            self.quiet -= 1

    # Facts.

    def state(self, key, local, make, *, broad=False):
        """Add a fact once. Drop one about an arbitrary index after its claim.

        Few proofs need a broad fact, and it makes an example hard to find. So a claim gets it only in a first try.
        """
        if key in self.known or key in self.passing:
            return
        (self.passing if local else self.known).add(key)
        fact = make()
        if broad:
            self.broad.append((fact, local))
        elif local:
            self.local.append(fact)
        else:
            self.check.add(fact)

    def settle(self):
        """The claim at hand is proved. Its arbitrary index helps nobody else."""
        self.local.clear()
        self.passing.clear()
        self.binders.clear()
        self.broad = [pair for pair in self.broad if not pair[-1]]
        self.calls = [call for call in self.calls if not call[-1]]

    def mark(self):
        return len(self.local), set(self.passing), len(self.broad), len(self.calls)

    def release(self, mark):
        """Forget what was said about an index that goes back under its all(..)."""
        size, self.passing, broad, calls = mark
        del self.local[size:]
        self.broad[broad:] = [pair for pair in self.broad[broad:] if not pair[-1]]
        self.calls[calls:] = [call for call in self.calls[calls:] if not call[-1]]

    def explain(self, d, actual, name, array):
        """Everything that the proof of a definition promises about one call."""
        ops = self.check.ops
        local = self.mentions(self.terms(actual), self.binders)
        spot = name, self.form(self.index(d, actual))
        if ("unfold", spot) in self.known or ("unfold", spot) in self.passing:
            return
        self.state(("unfold", spot), local, lambda: self.unfolding(d, actual))
        if d.count is not None:
            # A claim about every index from 0 names no call at 0.
            start = d.shorter(actual, ops.IntVal(0))
            self.state(("unfold", (name, self.form(self.index(d, start)))), local, lambda: self.unfolding(d, start))
        if d.growth and not d.growth[0] < 0 < d.growth[1]:
            self.compare(d, actual, name, local)
        if d.framed:
            self.rewind(d, actual, local)
        self.calls.append((d, actual, name, local))
        if self.heads is not None and not local:
            self.heads.append((d, actual))
        if local:
            # The proof for one index often needs the next one too.
            self.step(d, actual)

    def step(self, d, actual):
        if d.count is None or self.ahead:
            return
        self.ahead = True
        try:
            self.value(d, d.shorter(actual, d.at(actual)+1))
        finally:
            self.ahead = False

    def forward(self, counters):
        """The loop is about to take one more step from its invariants. Say what that step adds."""
        heads, self.heads = self.heads, None
        places = {self.form(term) for term in counters} if heads else ()
        for d, actual in heads:
            if d.count is not None and self.form(d.at(actual)) in places:
                self.step(d, actual)

    def unfolding(self, d, actual):
        ops = self.check.ops
        domain, out = self.domain(d, actual), self.cell(d, actual)
        self.open.append(d.fn.symbol)
        try:
            facts = [out == self.check.reading(d.fn, actual)]
        finally:
            self.open.pop()
        return ops.Implies(domain, ops.And(*facts, *self.promises(d, actual, out)))

    def promises(self, d, actual, out):
        self.quiet += 1
        try:
            found = [self.check.predicate(clause, {**actual, "out": out}, actual, owner=d.fn) for clause in d.fn.post]
            return found+bound(self.check, d, actual, out)
        finally:
            self.quiet -= 1

    def promise(self, d, actual, under):
        """The index of an all(..) can be any number here. What the function promises holds for each of them."""
        terms = list(self.terms(actual))

        def fact():
            with self.inside(d):
                claims = self.promises(d, actual, self.cell(d, actual))
                claim = self.check.ops.Implies(self.domain(d, actual), self.check.ops.And(*claims))
            for name in sorted(name for name in under if self.mentions(terms, {name})):
                claim = self.check.ops.ForAll(self.check.ops.Int(name), claim)
            return claim

        if d.fn.post or d.steps is not None:
            self.state(("promise", d.fn.symbol, *map(self.key, terms)), self.mentions(terms, self.binders.keys()-under), fact,
                       broad=True)

    def domain(self, d, actual):
        """What makes this a real call. Outside of it a cell can hold any value."""
        check, ops, bounds = self.check, self.check.ops, self.check.program.bounds
        facts = []
        for name, ty, mode in d.fn.params:
            value = actual[name]
            if name in d.slices:
                element = "u8" if ty == "Bytes" else ty
                limit = bounds["usize"][1] if element == "u8" else storage.limit(bounds, element)
                facts += [0 <= value.length, value.length <= limit]
                lo, hi = bounds[element]
                facts += [ops.And(lo <= item, item <= hi) for item in self.written(d, value.data, element)]
            elif ty in bounds:
                lo, hi = bounds[ty]
                facts.append(ops.And(lo <= value, value <= hi))
        self.quiet += 1
        try:
            facts += [check.predicate(clause, actual, owner=d.fn) for clause in d.fn.pre]
        finally:
            self.quiet -= 1
        return ops.And(*facts)

    def written(self, d, data, element):
        """Numbers that somebody put into this slice and that may lie outside its element type.

        A contract can build byte(300). A write in a branch that this input
        does not take can have any value too.
        """
        lo, hi = self.check.program.bounds[element]
        found, seen, todo = [], set(), [data]
        while todo:
            term = todo.pop()
            if self.key(term) in seen:
                continue
            seen.add(self.key(term))
            op, args = self.parts(term)
            if op == "array" and self.elements.get(args[0]) == element:
                continue
            if op == "store":
                todo.append(args[0])
                found.append(args[2])
            elif op == "fill":
                found.append(args[0])
            elif op == "if":
                todo.extend(args[1:])
            elif op != "lambda" or not self.joined(args[1], element, todo):
                self.check.unsupported(self.check.fn.node, f"{d.fn.name} of a list that a contract builds")
        return [item for item in found if not self.typed(item, element, lo, hi)]

    def typed(self, item, element, lo, hi):
        if self.check.ops.is_int_value(item):
            return lo <= item.as_long() <= hi
        op, args = self.parts(item)
        return op == "read" and self.elements.get(args[0]) == element

    def joined(self, body, element, todo):
        """A list made of parts of other lists. Its cells are choices between theirs."""
        rest = [body]
        while rest:
            op, args = self.parts(rest.pop())
            if op == "if":
                rest.extend(args[1:])
            elif op == "select":
                todo.append(args[0])
            elif op != "read" or self.elements.get(args[0]) != element:
                return False
        return True

    def compare(self, d, actual, name, local):
        """Relate this value to the other known values of the same table."""
        numbers = [self.form(term) for _, term in self.numbers(d, actual)[1:]]
        n = d.at(actual)
        others = [(prior, near) for e, prior, table, near in self.calls if table == name and
                  numbers == [self.form(term) for _, term in self.numbers(d, prior)[1:]]]
        for prior, near in others:
            m = d.at(prior)
            if self.form(m) != self.form(n) and self.form(m) != ((), 0) and self.form(n) != ((), 0):
                key = "growth", name, tuple(numbers), self.form(m), self.form(n)
                self.state(key, local or near, lambda: self.between(d, prior, actual, d.growth))

    def between(self, d, before, after, growth):
        """Each step from one call to the other adds at least lo and at most hi."""
        ops = self.check.ops
        lo, hi = growth
        gap = self.normal(d.at(after)-d.at(before))
        change = self.cell(d, after)-self.cell(d, before)
        # The induction fixes every other slice length, including lengths
        # used only by requires and therefore absent from the table index.
        lengths = [before[name].length == after[name].length for name in d.slices if name != d.count]
        return ops.Implies(ops.And(self.domain(d, before), self.domain(d, after), *lengths), ops.And(
            ops.Implies(gap >= 0, ops.And(gap*lo <= change, change <= gap*hi)),
            ops.Implies(gap <= 0, ops.And(gap*hi <= change, change <= gap*lo))))

    def rewind(self, d, actual, local):
        """A write at k leaves every value alone that stops at or before k."""
        ops, n = self.check.ops, d.at(actual)
        for name in d.slices:
            view = actual[name]
            op, args = self.parts(view.data)
            if op != "store" or self.depth > 4:  # A written text has one write for each byte.
                continue
            before, k, _ = args
            found, gap = self.linear(view.start+n-k)
            # Often the distance to the write is a plain number. Then say only what matters.
            for back in (0, 1) if found else (0,) if gap <= 0 else (1,) if gap == 1 else ():
                m = self.normal(n-back)
                new, old = ({**(e := d.shorter(actual, m)), name: replace(e[name], data=data)}
                            for data in (view.data, before))
                self.depth += 1
                self.state(("write", self.key(view.data), self.form(self.index(d, new)), self.form(view.start)), local,
                           lambda: ops.Implies(
                               ops.And(0 <= m, view.start+m <= k, self.domain(d, new), self.domain(d, old)),
                               self.cell(d, new) == self.value(d, old, unfold=self.parts(before)[0] != "array")))
                self.depth -= 1

    def same(self, d, first, second):
        """Equal numbers and equal cells below n give equal values."""
        ops, tests = self.check.ops, []
        tests += [a == b for (_, a), (_, b) in zip(self.numbers(d, first), self.numbers(d, second), strict=True)]
        cell = ops.Int("cell")
        for name in d.slices:
            a, b = first[name], second[name]
            if name != d.count and name not in d.sized:
                tests.append(a.length == b.length)
            if self.key(a.data) != self.key(b.data) or self.form(a.start) != self.form(b.start):
                tests.append(ops.ForAll(cell, ops.Implies(ops.And(0 <= cell, cell < d.at(first)),
                                                          a.data[a.start+cell] == b.data[b.start+cell])))
        return ops.Implies(ops.And(*tests, self.domain(d, first), self.domain(d, second)),
                           self.cell(d, first) == self.cell(d, second))

    def equate(self, left, right):
        """A claim relates calls on two lists. Offer the reason that both lists hold the same cells.

        In sum(after)+x==sum(before)+y only the last cells may differ, so look one step earlier.
        """
        if left.kind == right.kind == "proof_call":
            self.offer(left, right, 0)
        elif self.check.polarity is not None:
            for first in calls(left):
                for second in calls(right):
                    self.offer(first, second, 1)

    def offer(self, first, second, back):
        d = self.check.program.definitions.get(first.text)
        a, b = self.applied.get(id(first)), self.applied.get(id(second))
        if first.text != second.text or d is None or not d.framed or a is None or b is None:
            return
        if any(self.key(a[name].data) != self.key(b[name].data) for name in d.slices):
            with self.inside(d):
                if back:
                    a, b = (d.shorter(actual, self.normal(d.at(actual)-back)) for actual in (a, b))
                terms = [*self.terms(a), *self.terms(b)]
                self.state(("same", d.fn.symbol, *map(self.key, terms)), self.mentions(terms, self.binders),
                           lambda: self.same(d, a, b))


def bound(check, d, actual, out):
    """Slop's own promise. The base values and the steps on the way limit the result."""
    if d.steps is None:
        return []
    least, most = check.program.bounds[d.fn.result]
    low, high, lo, hi = d.steps
    lo, hi = min(lo, 0), max(hi, 0)
    rank = check.measure(d.fn, actual) if lo or hi else None
    return ([low+rank*lo <= out if lo else low <= out] if low > least or lo else [])+(
        [out <= high+rank*hi if hi else out <= high] if high < most or hi else [])


def apply(check, node, actual, guard):
    """Read a call in a contract."""
    tables, d = check.tables, check.program.definitions[node.text]
    # The other version of a program can use other names for the same parameters.
    actual = {name: tables.trim(value) for (name, _, _), value in zip(d.fn.params, actual.values(), strict=True)}
    under = {name for name, free in tables.binders.items() if not free}
    index = tables.mentions(tables.terms(actual), under)
    if index:
        tables.promise(d, actual, under)
    # Without a guard this is no check of the contract itself. Then an index
    # under all(..) is no single number, and nothing else can be said about it.
    hidden = index and guard is None
    tables.applied[id(node)] = None if hidden else actual
    return tables.value(d, actual, unfold=not hidden)


def unknowns(check, values):
    """The names of all unknown values in these arguments and results."""
    from . import outcomes

    parts = dict(enumerate(part for part in outcomes.leaves(values) if hasattr(part, "data") or check.ops.is_expr(part)))
    return set(check.tables.unknowns(check.tables.terms(parts)))


def mistakes(check, model):
    """The calls that have another value in this example than the function gives them."""
    found = []
    for d, actual, _, _ in check.tables.calls:
        if check.tables.mentions(check.tables.terms(actual), check.tables.spare):
            continue
        given = contracts.values(model, actual)
        took = contracts.values(model, check.tables.cell(d, actual))
        if (real := computed(check, d, given)) not in (None, took):
            found.append((d, actual, given, took, real))
    return found


def forbidden(check, model):
    """Do these inputs break a requires clause? Under all(..) its calls can have another value in an example."""
    from . import evaluate

    # A comparison can be disproved by an input that the old version
    # accepts and the new one refuses. Admission belongs to the old one.
    program, fn, inputs = check.admission or (check.program, check.fn, check.initial)
    clauses = getattr(fn, "pre", ())  # The rule of a record has none.
    if not any(uses(program, clause) for clause in clauses):
        return False
    return not evaluate.admits(program, fn, contracts.values(model, inputs))


def permits(check, model, clause, outcome):
    """A folded call under a quantifier may lack an individual table cell to check."""
    from . import evaluate

    if not uses(check.program, clause):
        return False
    try:
        return evaluate.permits(check.program, replace(check.fn, post=(clause,)),
                                contracts.values(model, check.initial), contracts.values(model, outcome))
    except evaluate.Stopped as exc:
        raise evaluate.Unsupported(str(exc)) from exc


def computed(check, d, given):
    """What the function returns for these arguments, or None outside its domain."""
    from . import evaluate

    if any(value["len"] > WIDE for value in map(given.get, d.slices)) or d.count and d.count not in d.slices and given[d.count] > WIDE:
        raise evaluate.Unsupported("too long to run for a message")
    program = d.program or check.program
    try:
        if evaluate.admits(program, d.fn, given):
            return evaluate.meaning(program, d.fn, given)
    except evaluate.Stopped as exc:
        raise evaluate.Unsupported(str(exc)) from exc


def corrected(check, d, actual, given, *_):
    """What the function gives for these arguments and on the way there, as facts."""
    from . import outcomes

    ops = check.ops
    here = [fact for name, term in actual.items() for fact in outcomes.fixed(ops, term, given[name])]
    steps = [(given, actual)]
    if d.count is not None:
        n = given[d.count]
        most = n["len"] if d.count in d.slices else n
        steps = [({**given, d.count: {**n, "len": size, "items": [item for item in n["items"] if item[0] < size]}
                   if d.count in d.slices else size}, d.shorter(actual, ops.IntVal(size))) for size in range(most+1)]
    for smaller, term in steps:
        if (real := computed(check, d, smaller)) is not None:
            yield ops.Implies(ops.And(*here), next(outcomes.fixed(ops, check.tables.cell(d, term), real)))


def unconfirmed(d, actual, given, took, real):
    from .focus_proof import show_argument

    name = d.fn.name
    call = f"{name}({', '.join(f'{key}={show_argument(value)}' for key, value in given.items())})"
    return (f"{UNCONFIRMED}Slop took {call} as {show_argument(took)} here, but it is {show_argument(real)}. "
            f"A fact about {name} is missing. Add it as an invariant, a prove statement or a lemma")


# What one step changes. Both facts are only a help, so a proof that stays open costs nothing but the fact.

def learn(check, d):
    """Prove the growth of a definition and that only the first n cells matter. Return the number of proofs."""
    tables, inner = check.tables, [call.args for call in check.calls if call.target is d.fn]
    if d.count is None or not inner or not all(one_less(tables, d, check.initial, args) for args in inner):
        return 0
    if d.steps is not None:
        _, _, lo, hi = d.steps
        for growth in dict.fromkeys(((lo, hi), (min(lo, 0), max(hi, 0)))):
            if not lo < 0 < hi and grows(check.program, d, growth):
                d.growth = growth
                break
    d.framed = bool(d.slices) and reads_below(check.program, d)
    return bool(d.growth)+d.framed


def one_less(tables, d, given, args):
    """Does this inner call only take one off the number that counts down?"""
    before, after = d.shorter(given, d.at(given)-1), {name: tables.trim(value) for name, value in args.items()}
    return ([tables.form(term) for _, term in tables.numbers(d, before)] ==
            [tables.form(term) for _, term in tables.numbers(d, after)] and
            all(tables.key(before[name].data) == tables.key(after[name].data) and
                tables.form(before[name].start) == tables.form(after[name].start) for name in d.slices))


def grows(program, d, growth):
    """Each step from m to n adds lo..hi. If that holds up to n-1, then it holds up to n."""
    check = fresh_check(program, d)
    ops, tables, top = check.ops, check.tables, check.initial
    ty = "usize" if d.count in d.slices else next(ty for name, ty, _ in d.fn.params if name == d.count)
    n, m = d.at(top), check.fresh(ty, d.fn.node)
    low = d.shorter(top, m)
    tables.value(d, top)
    check.add(ops.Implies(m < n, tables.between(d, low, d.shorter(top, n-1), growth)))
    return check.settles("refutation", ops.And(m <= n, ops.Not(tables.between(d, low, top, growth))), d.fn.node)


def reads_below(program, d):
    """Two calls whose first n cells and numbers are the same give the same value."""
    check = fresh_check(program, d)
    ops, tables, first = check.ops, check.tables, check.initial
    second = {**first, **{name: check.rewritten(first[name], d.fn.node) for name in d.slices}}
    twins = {tables.key(first[name].data): second[name].data for name in d.slices}
    n, cell = d.at(first), ops.Int("cell")
    check.add(tables.domain(d, second))
    check.add(*(ops.ForAll(cell, ops.Implies(ops.And(0 <= cell, cell < n), first[name].data[first[name].start+cell] ==
                                             second[name].data[second[name].start+cell])) for name in d.slices))
    a, b = tables.value(d, first), tables.value(d, second)
    for e, actual, _, _ in list(tables.calls):
        # A definition that this one uses has the same property, proved before.
        if e is not d and e.framed and all(tables.key(actual[name].data) in twins for name in e.slices):
            check.add(tables.same(e, actual, {**actual, **{name: replace(
                actual[name], data=twins[tables.key(actual[name].data)]) for name in e.slices}}))
    before, after = d.shorter(first, n-1), d.shorter(second, n-1)
    check.add(ops.Implies(ops.And(n > 0, tables.domain(d, before), tables.domain(d, after)),
                          tables.cell(d, before) == tables.cell(d, after)))
    return check.settles("refutation", a != b, d.fn.node)


def fresh_check(program, d):
    check = contracts.Check(program, d.fn)
    check.enter()
    check.add(*(check.predicate(clause, check.initial) for clause in d.fn.pre))
    return check


# Examples.

class Worked(Tables):
    """Every call worked out in full, for inputs that need at most limit steps.

    No unknown array is left, so an example for such a question is a real one.
    """

    def __init__(self, check, limit):
        super().__init__(check)
        self.limit = limit
        self.left = {}
        self.done = {}

    def state(self, key, local, make, *, broad=False):
        pass

    def choose(self, d, actual, unfold):
        check, symbol = self.check, d.fn.symbol
        left = self.left.get(symbol, self.limit+1)-1
        if symbol not in self.left:
            rank = self.normal(check.measure(d.fn, actual))
            self.small += [0 <= rank, rank <= self.limit]
        if left < 0:
            # The number falls with each step, so no input of this size gets here.
            return check.ops.BoolVal(False) if d.fn.result == "Bool" else check.ops.IntVal(0)
        views = [actual[name] for name in d.slices]
        key = (symbol, left, *((self.key(view.data), self.form(view.start), self.form(view.length)) for view in views),
               *(self.form(term) for _, term in self.numbers(d, actual)))
        if key not in self.done:
            before, self.small = self.small, []
            outer = self.left.get(symbol)
            self.left[symbol] = left
            try:
                self.done[key] = check.reading(d.fn, actual), self.small
            finally:
                self.small = before
                if outer is None:
                    del self.left[symbol]
                else:
                    self.left[symbol] = outer
        value, conditions = self.done[key]
        self.small += conditions
        return value

    def every(self, start, end, name, claim):
        """all(..) over a definition. Take one index at a time if the work depends on the index."""
        ops, before = self.check.ops, len(self.small)
        index = ops.Int(name)
        value = claim(index)
        if not self.mentions(self.small[before:], {name}):
            return ops.ForAll(index, ops.Implies(ops.And(start <= index, index < end), value))
        del self.small[before:]
        self.small.append(end-start <= self.limit+1)
        return ops.And(*(ops.Implies(start+k < end, claim(self.normal(start+k))) for k in range(self.limit+1)))


def worked(check, limit):
    """A new check of the same function that works every call out."""
    probe = contracts.Check(check.program, check.fn)
    probe.tables = Worked(probe, limit)
    return probe


def probes(check):
    """The checks to look for an example with, in this order. The given one leaves the calls as they are."""
    if any(uses(check.program, clause) for clause in (*check.fn.pre, *check.fn.post)):
        return (*(worked(check, limit) for limit in SHORT), check, *(worked(check, limit) for limit in LONG))
    return check,


def example(check, site, claim, folded, message, *, inputs=None):
    """Is there a real input and outcome for this claim? None if nothing was found.

    An unknown array can hold any value, so a folded example counts for nothing. No folded example at all is
    a proof that there is none.
    """
    def found(limit):
        try:
            if inputs is None:
                probe = worked(check, limit)
                probe.enter()
            else:
                probe = inputs(limit)
            probe.add(*(probe.predicate(clause, probe.initial) for clause in check.fn.pre))
            test = claim(probe, probe.outcome())
            return probe.settles("witness", probe.ops.And(test, *probe.tables.small), site)
        except contracts.Rejected:
            return False  # Too large to work out. A larger limit will not help either.

    if any(map(found, SHORT)):
        return True
    none = check.settles("refutation", folded(), site)
    check.tables.settle()
    if none:
        return False
    if any(map(found, LONG)):
        return True
    check.reject(site, "unknown", message)
