"""Cross-check lexical transfers and named vector loans on the proof tree.

The native checker supplies resolved places, exclusive argument disjointness,
non-escaping views and single-owner types. Revisit the lifetime of each move
and each named view before treating immutable array snapshots as independent.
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


@dataclass
class Scope:
    moved: set = field(default_factory=set)
    views: dict = field(default_factory=dict)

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
        nonlocal moves, views
        k, a = node.kind, node.args
        if k in PROOF_ONLY:
            reads(node, scope)
            return
        if k in ("block", "range_loop", "loop", "return"):
            # A view ends with its block. Transfers between bindings stay
            # inside one block. A return transfers only on its exiting path.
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
            init = a[-1]
            if operation(init) == "view" or (init.kind == "slice" and init.ty.startswith("0V")):
                source = place(init)
                if not source:
                    program.reject(fn, init, "loan_origin", "a vector view needs a named source")
                scope.views[a[0].text] = source
                views += 1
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
        mutating = (k == "borrow_mut" or k == "method" and operation(node) != "view" or
                    k == "implicit_call" and a[0].text in program.functions and
                    program.functions[a[0].text].params[0][2] == "exclusive")
        if moving or mutating:
            for name, source in scope.views.items():
                if overlaps(path, source):
                    program.reject(fn, node, "live_view", "a named view still borrows this owner",
                                   owner=".".join(source), view=name)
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
    return {"moves": moves, "named_views": views}
