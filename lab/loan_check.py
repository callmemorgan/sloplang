"""Cross-check lexical transfers and named vector loans on the proof tree.

The native checker supplies resolved places, exclusive argument disjointness,
non-escaping views and single-owner types. Revisit the lifetime of each move
and each named view before treating immutable array snapshots as independent.

The native checker looks for the last read of a view and forbids every write
before it. This file starts from each write instead and forbids every later read.
"""

from dataclasses import dataclass, field

if __package__:
    from .induction import PROOF_ONLY
    from .storage import BINDINGS, operation
else:
    from induction import PROOF_ONLY
    from storage import BINDINGS, operation


def place(node):
    if node.kind == "NAME":
        return (node.text,)
    if node.kind in ("variable", "borrow_mut", "field", "length"):
        return tuple(n.text for n in node.args)
    if node.kind == "project":
        return place(node.args[0]) + (node.args[1].text,)
    if node.kind in ("slice", "index", "slot_index", "method"):
        return place(node.args[0])
    if operation(node) == "view":
        return place(node.args[1])
    return ()


def overlaps(left, right):
    length = min(len(left), len(right))
    return length > 0 and left[:length] == right[:length]


def is_view(node):
    return operation(node) == "view" or node.kind == "slice" and node.ty.startswith("0V")


def written(program, node):
    """Return the place that a node can write to, and whether it moves the owner away."""
    kind = node.kind
    if operation(node) == "move":
        return place(node.args[1]), True
    if kind == "implicit_call":
        function = program.functions.get(node.args[0].text)
        return ("self",) if function and function.params[0][2].startswith("exclusive") else (), False
    if kind == "assign":
        return (node.args[0].text,), False
    if kind == "borrow_mut" or kind == "method" and operation(node) != "view":
        return place(node), False
    return (), False


def names_in(node):
    """List the names that a node reads directly. An inner node lists its own."""
    if node.kind in ("variable", "field", "length", "index", "slice", "slot_index", "method", "borrow_mut"):
        if node.args[0].kind == "NAME":
            yield node.args[0].text


def names_after(node):
    """List the names that a node reads only once its operands are ready. An operand could write first.

    An index and a slice read their base late. Whatever takes a view, or a row or field of one, reads its
    elements later still. The compiler protects the whole statement here, so this can also name a finished read.
    """
    yield from place(node)[:1] if node.kind in ("index", "slice", "slot_index") else ()
    for child in node.args:
        if child.kind != "NAME":
            yield from place(child)[:1]


def reads_in(node):
    """List every name that a node or anything in it reads."""
    if not (node.kind == "call" and node.args[0].text == "old"):
        yield from names_in(node)
        for child in node.args:
            yield from reads_in(child)


def check_views(program, fn):
    """Reject a read of a view after a write to its source. Return the number of named views."""
    found = set()

    def refuse(names, views, stale):
        for name in names:
            if name in stale:
                program.reject(fn, stale[name], "live_view", "a named view still borrows this owner",
                               owner=".".join(views[name]), view=name)

    def visit(node, views, stale):
        kind, args = node.kind, node.args
        if kind == "call" and args[0].text == "old":
            return
        refuse(names_in(node), views, stale)
        if kind in ("branch", "match"):
            visit(args[0], views, stale)
            before = dict(stale)
            for arm in args[1:]:
                after = dict(before)
                visit(arm, dict(views), after)
                stale.update((name, after[name]) for name in views if name in after)
            return
        if kind in ("block", "scratch", "range_loop", "loop", "return"):
            inner, later = dict(views), dict(stale)
            for statement in args:
                visit(statement, inner, later)
            old = {name: later[name] for name in views if name in later}
            if old:
                # The next round reads the view again, even if this one wrote after the read.
                for statement in {"range_loop": args[3:], "loop": args}.get(kind, ()):
                    refuse(reads_in(statement), views, old)
            stale.update(old)
            return
        if kind in BINDINGS:
            name, value = args[0].text, args[-1]
            visit(value, views, stale)
            views.pop(name, None)
            stale.pop(name, None)
            if is_view(value):
                source = place(value)
                if not source:
                    program.reject(fn, value, "loan_origin", "a vector view needs a named source")
                # A view of a view reads the storage of the first owner.
                views[name] = views[source[0]] if source[0] in views else source
                found.add(id(node))
            return
        path, _ = written(program, node)
        if path:
            stale.update((name, node) for name, source in views.items() if overlaps(path, source))
        for child in args:
            visit(child, views, stale)
        refuse(names_after(node), views, stale)

    visit(fn.body, {}, {})
    return len(found)


@dataclass
class Scope:
    moved: set = field(default_factory=set)
    views: set = field(default_factory=set)

    def nested(self):
        return Scope(self.moved.copy(), self.views.copy())


def check(program):
    moves = views = 0

    def reads(node, scope):
        # A logical expression observes names but never moves or borrows
        # storage. old(...) refers to the function's entry snapshot.
        if node.kind == "call" and node.args[0].text == "old":
            return
        if node.kind in ("variable", "field", "length", "index", "slice") and node.args[0].kind == "NAME":
            owner = node.args[0].text
            if owner in scope.moved:
                program.reject(fn, node, "use_after_move", "an owner has already been transferred", owner=owner)
        for child in node.args:
            reads(child, scope)

    def visit(node, scope):
        nonlocal moves
        k, a = node.kind, node.args
        if k in PROOF_ONLY:
            reads(node, scope)
            return
        if k in ("block", "scratch", "range_loop", "loop", "return"):
            # Transfers between bindings stay inside one block. A return
            # transfers only on its exiting path.
            local = scope.nested()
            for statement in a:
                visit(statement, local)
            return
        if k in ("branch", "match"):
            visit(a[0], scope)
            for arm in a[1:]:
                visit(arm, scope.nested())
            return
        if k in BINDINGS:
            visit(a[-1], scope)
            if is_view(a[-1]):
                scope.views.add(a[0].text)
            return
        moving = operation(node) == "move"
        if moving:
            path = place(a[1])
        elif k == "implicit_call":
            path = ("self",)
        elif k == "assign":
            path = (a[0].text,)
        elif k != "NAME":
            path = place(node)
        else:
            return
        if path and path[0] in scope.moved:
            program.reject(fn, node, "use_after_move", "an owner has already been transferred", owner=path[0])
        if moving:
            if len(path) != 1 or path[0] in loans or path[0] in scope.views:
                program.reject(fn, node, "borrowed_move", "a loan cannot transfer ownership")
            moves += 1
            scope.moved.add(path[0])
            return
        for child in a:
            visit(child, scope)

    for fn in program.functions.values():
        loans = {name for name, _, mode in fn.params if mode in ("borrowed", "shared", "exclusive")}
        visit(fn.body, Scope())
        views += check_views(program, fn)
    return {"moves": moves, "named_views": views}
