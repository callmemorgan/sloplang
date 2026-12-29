"""Cross-check lexical transfers and named vector loans on the proof tree.

The native checker supplies resolved places, exclusive argument disjointness,
non-escaping views and single-owner types. Revisit the lifetime of each move
and each named view before treating immutable array snapshots as independent.

The native checker looks for the last read of a view and forbids every write
before it. This file starts from each write instead and forbids every later read.
"""

from dataclasses import dataclass, field

from .induction import PROOF_ONLY
from .storage import BINDINGS, element, indexed_field, operation


WRITES = ("exclusive", "exclusive_slice")
LENT = ("0V", "ByteView")
BYTE_STORAGE = ("0Vu8", "ByteVec", "ByteView")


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


def shows(node):
    """List the places whose elements a value shows without copying them."""
    if node.kind in ("branch", "match"):
        return [p for arm in node.args[1:] for p in shows(arm)]
    if node.kind in ("block", "arm"):
        return shows(node.args[-1]) if node.args else []
    if node.kind in ("variable", "field", "project", "slice", "index", "slot_index") or operation(node) == "view":
        return [place(node)]
    return []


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
    if kind == "store":
        slot, _ = indexed_field(node.args[0])
        return place(slot or node.args[0]), False
    if kind == "borrow_mut" or kind == "method" and operation(node) != "view":
        return place(node), False
    return (), False


def writes_in(program, node):
    """List every place that a node or anything in it can write to."""
    yield written(program, node)[0]
    for child in node.args:
        yield from writes_in(program, child)


def names_in(node):
    """List the names that a node reads directly. An inner node lists its own."""
    if node.kind in ("variable", "field", "length", "index", "slice", "slot_index", "method", "borrow_mut"):
        if node.args[0].kind == "NAME":
            yield node.args[0].text
    elif node.kind == "implicit_call":
        yield "self"


def names_after(node):
    """List the names that a node reads only once its operands are ready. An operand could write first.

    An index and a slice read their base late. Whatever takes a view, or a row or field of one, reads its
    elements later still. The compiler protects the whole statement here, so this can also name a finished read.
    """
    yield from place(node)[:1] if node.kind in ("index", "slice", "slot_index") else ()
    if node.kind == "implicit_call":
        yield "self"
    for child in node.args:
        if child.kind != "NAME":
            yield from place(child)[:1]
            for path in shows(child):
                yield from path[:1]


def old_index(node):
    """Return the index in old(xs[i]). It is the only part of old(...) that can use a name that came later."""
    return [slot.args[1] for cell in node.args[1:] if (slot := indexed_field(cell)[0]) is not None]


def reads_in(node):
    """List every name that a node or anything in it reads."""
    if node.kind == "call" and node.args[0].text == "old":
        for index in old_index(node):
            yield from reads_in(index)
    else:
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

    fixed = {name for name, _, mode in fn.params if mode in ("borrowed", "shared")}

    def visit(node, views, stale):
        kind, args = node.kind, node.args
        if kind == "call" and args[0].text == "old":
            for index in old_index(node):
                visit(index, views, stale)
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
            elif value.ty.startswith(LENT) and shows(value):
                program.reject(fn, value, "loan_origin", "a vector view needs a named source")
            return
        path, _ = written(program, node)
        if path:
            if path[0] in views or path[0] in fixed:
                program.reject(fn, node, "borrow_mode", "a read-only place cannot change", name=path[0])
            stale.update((name, node) for name, source in views.items() if overlaps(path, source))
        for child in args:
            visit(child, views, stale)
        refuse(names_after(node), views, stale)

    visit(fn.body, {}, {})
    return len(found)


@dataclass
class Scope:
    moved: set = field(default_factory=set)
    views: dict = field(default_factory=dict)  # Each view and the place of its first owner.

    guards: tuple = ()

    def nested(self):
        return Scope(self.moved.copy(), self.views.copy(), self.guards)


def named(node):
    """Does a path name one place, without an index or a range in it?"""
    return node.kind in ("NAME", "variable", "field", "borrow_mut") or node.kind == "project" and named(node.args[0])


def strides(node, fixed):
    """Expand a bound into products of names. Each is a sorted tuple with a count, in the order they were written."""
    if node.kind == "number":
        return [((), int(node.args[0].text))]
    if node.kind in ("add", "sub"):
        sign = 1 if node.kind == "add" else -1
        return strides(node.args[0], fixed) + [(key, sign*count) for key, count in strides(node.args[1], fixed)]
    if node.kind == "binary" and node.args[1].text == "*":
        return times(strides(node.args[0], fixed), strides(node.args[2], fixed))
    if node.kind == "binary" and node.args[1].text == "/":
        parts = [sorted(total(strides(n, fixed)).items()) for n in (node.args[0], node.args[2])]
        return [((repr(parts),), 1)]
    path = place(node) if named(node) or node.kind == "length" else ()
    if not path or not fixed(path):
        raise ValueError
    return [((repr(path),), 1)]


def times(left, right):
    # The compiler never needs more products than this for one bound.
    if len(left)*len(right) > 256:
        raise ValueError
    return [(tuple(sorted(a + b)), m*n) for a, m in left for b, n in right]


def total(products):
    found = {}
    for key, count in products:
        found[key] = found.get(key, 0) + count
    return found


def never_above(high, low, order=()):
    """Prove high <= low for names that are at least zero.

    Checked usize arithmetic stops on overflow, so every expansion is exact.
    A known order x <= y also gives x*m <= y*m for each product m. Take each m
    from the bounds themselves. A product 3*j*w there suggests 3*w for j.
    """
    gap = [*low, *((key, -count) for key, count in high)]
    if not order:
        return min(total(gap).values()) >= 0
    scales = {(key[:i] + key[i+1:], abs(count)) for key, count in gap for i in range(len(key))}
    return any(min(total(gap + times(order, [(key, -count)])).values()) >= 0 for key, count in scales)


def disjoint(program, call, first, second, guards):
    """Prove two explicit ranges separate even before symbolic execution. One of them can be a read."""
    pair = first, second
    if any(arg is None or arg.kind != "slice" or len(arg.args) != 3 or not named(arg.args[0]) for arg in pair):
        return False
    if place(first) != place(second) or all(arg.args[0].kind != "borrow_mut" for arg in pair):
        return False
    written_roots = {p[0] for p in writes_in(program, call) if p}

    def bound(n):
        if n.kind == "number":
            digits = n.args[0].text.lstrip("0") or "0"
            if len(digits) <= 20 and digits.isascii() and digits.isdecimal():
                return int(digits)
        if n.kind in ("add", "sub"):
            return n.kind, bound(n.args[0]), bound(n.args[1])
        if n.kind == "binary" and n.args[1].text == "/":
            return "/", bound(n.args[0]), bound(n.args[2])
        if n.kind in ("variable", "field", "length", "project"):
            base = n
            while base.kind == "project":
                base = base.args[0]
            if base.kind in ("variable", "field", "length") and place(n):
                # A bound read twice may change during argument evaluation.
                path = place(n)
                if path[0] not in written_roots or path == place(first) + ("len",):
                    return n.kind, path
                return object()
        raise ValueError

    def le(a, b):
        if isinstance(a, int) and isinstance(b, int):
            return a <= b
        if a == b:
            return True
        if isinstance(a, tuple) and a[0] == "sub":
            return le(a[1], b)
        return isinstance(b, tuple) and b[0] == "add" and le(a, b[1])

    def simple(n):
        try:
            return bound(n)
        except ValueError:
            # A product, for example. Only its expansion below can order it.
            return object()

    lo, hi, start, stop = (simple(n) for arg in pair for n in arg.args[1:])
    if le(hi, start) or le(stop, lo) or lo == hi or start == stop:
        return True

    try:
        ends = [strides(n, lambda path: path[0] not in written_roots or path == place(first) + ("len",))
                for arg in pair for n in arg.args[1:]]
    except ValueError:
        ends = None

    def apart(order=()):
        # One range ends before the other starts, or one of them is empty.
        return ends is not None and any(never_above(ends[high], ends[low], order)
                                        for high, low in ((1, 2), (3, 0), (1, 0), (3, 2)))

    def ordered(low, high, strict, changes):
        """Use low <= high or low < high, but only for names that nothing in its scope writes."""
        try:
            low, high = (strides(n, lambda path: path[0] not in changes) for n in (low, high))
        except ValueError:
            return False
        return apart([*high, *((key, -count) for key, count in low), ((), -strict)])

    if apart():
        return True

    def separates(test, changes):
        if test.kind in ("both", "either"):
            combine = any if test.kind == "both" else all
            return combine(separates(part, changes) for part in test.args)
        if test.kind != "compare":
            return False
        x, op, y = test.args
        if x.ty != "usize" or any(p and p[0] in changes for p in touched_paths(test)):
            return False
        if (op.text in ("<", "<=", "==") and ordered(x, y, op.text == "<", changes) or
                op.text in (">", ">=", "==") and ordered(y, x, op.text == ">", changes)):
            return True
        a, b = simple(x), simple(y)
        return (op.text in ("<", "<=", "==") and a in (hi, stop) and b in (lo, start) or
                op.text in (">", ">=", "==") and b in (hi, stop) and a in (lo, start))

    for guard in guards:
        changes = {p[0] for p in writes_in(program, guard) if p}
        if guard.kind == "range_loop":
            # The index never changes in the body, and the loop reads its bounds once.
            index, low, high = guard.args[:3]
            if ordered(low, index, False, changes) or ordered(index, high, True, changes):
                return True
        elif separates(guard.args[0], changes):
            return True
    return False


def touched_paths(node):
    if node.kind != "NAME" and (path := place(node)):
        yield path
    for child in node.args:
        yield from touched_paths(child)


def check(program):
    moves = views = 0

    def reads(node, scope):
        # A logical expression observes names but never moves or borrows
        # storage. An index inside old(...) can still read a local name.
        if node.kind == "call" and node.args[0].text == "old":
            for part in old_index(node):
                reads(part, scope)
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
            for i, statement in enumerate(a):
                if k == "range_loop" and i == 3:
                    local.guards += (node,)
                visit(statement, local)
            return
        if k in ("branch", "match"):
            visit(a[0], scope)
            for i, arm in enumerate(a[1:]):
                inner = scope.nested()
                if k == "branch" and i == 0:
                    inner.guards += (node,)
                visit(arm, inner)
            return
        # A copied record slot has no reference back to the writable slice.
        if ((k in BINDINGS or k in ("assign", "ok", "err")) and not is_view(a[-1]) and
                a[-1].ty not in program.bounds and
                any(slices.get(origin(path, scope)[0]) == "u8" for path in shows(a[-1]) if path)):
            program.reject(fn, a[-1], "byte_loan", "this could keep a writable slice as immutable Bytes")
        if k in BINDINGS:
            visit(a[-1], scope)
            scope.views.pop(a[0].text, None)
            if is_view(a[-1]):
                scope.views[a[0].text] = origin(place(a[-1]), scope)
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
        if k in ("index", "slice", "slot_index", "method"):
            # The proof looks at the owner first, and C may evaluate the index first. A view has its own rule.
            if any(overlaps(place(node), p) for operand in a[1:] for p in writes_in(program, operand)):
                program.reject(fn, node, "loan_conflict", "overlapping access to a mutable argument")
        if k == "store":
            slot, _ = indexed_field(a[0])
            if slot and any(overlaps(place(slot), p) for p in writes_in(program, a[1])):
                program.reject(fn, node, "loan_conflict", "the value could invalidate the destination slot")
        if k in ("call", "implicit_call", "indirect_call"):
            separate(node, scope)
            passing(node, scope)
        for child in a:
            visit(child, scope)

    def origin(path, scope):
        """Follow a view to the storage of its first owner."""
        return scope.views.get(path[0], path) if path else path

    def separate(node, scope):
        """Two arguments of one call must not reach the same elements if it can write to them.

        The proof gives each argument its own contents. A write through one
        of them has to leave all the others alone. Only explicit ranges can
        share a place, and a writable one must be disjoint from every other.
        """
        if operation(node) == "extend":
            _, dst, src = node.args
            if any(overlaps(place(dst), origin(q, scope)) for q in touched_paths(src)):
                program.reject(fn, src, "loan_conflict", "cannot extend a vector from its own storage")
            return
        target = program.functions.get(node.args[0].text)
        if node.kind == "indirect_call" or target is None or all(mode not in WRITES for _, _, mode in target.params):
            return
        args = (None,)*(node.kind == "implicit_call") + node.args[1:]
        lent, seen = [], []
        for (_, ty, mode), arg in zip(target.params, args, strict=True):
            path = ("self",) if arg is None else origin(place(arg), scope)
            if mode in WRITES and arg is not None and arg.kind != "borrow_mut" and not (
                    arg.kind == "slice" and arg.args[0].kind == "borrow_mut"):
                program.reject(fn, arg, "borrow_mode", "expected an explicit mut argument")
            later = [path] if arg is None else [origin(p, scope) for p in touched_paths(arg)]
            for previous, other in lent:
                if any(overlaps(previous, b) for b in later):
                    if not disjoint(program, node, other, arg, scope.guards):
                        program.reject(fn, arg or node, "loan_conflict", "overlapping access to a mutable argument")
            if mode in WRITES:
                if not path or any(overlaps(path, b) and not disjoint(program, node, other, arg, scope.guards)
                                   for b, other in seen):
                    program.reject(fn, arg or node, "loan_conflict", "overlapping access to a mutable argument")
                lent.append((path, arg if mode == "exclusive_slice" else None))
            elif mode != "values" or keeps(ty):
                shown = [path] if arg is None else [origin(p, scope) for p in shows(arg)]
                # A Bytes parameter can also be a loan of vector storage.
                seen += [(p, arg) for p in shown if p and (mode != "values" or p[0] in byte_owners or
                                                         arg is not None and arg.ty in BYTE_STORAGE)]

    def keeps(ty):
        """Can a value of this type show bytes that belong to someone else?"""
        item = element(ty) or ty
        return item not in ("", "Unit", "Bool") and item not in program.bounds

    def passing(node, scope):
        """Bytes never change, so a callee may keep a Bytes argument.

        When the argument borrows storage, a result or a writable output
        could outlive it. An explicit snapshot makes an independent copy.
        """
        if operation(node) in ("snapshot", "view"):
            return
        target = program.functions.get(node.args[0].text)
        for i, arg in enumerate(node.args[1:], int(node.kind == "implicit_call")):
            if arg.ty in program.bounds or arg.kind == "borrow_mut" or (
                    arg.kind == "slice" and arg.args[0].kind == "borrow_mut"):
                continue
            if target:
                name, ty, mode = target.params[i]
                if (ty, mode) not in (("Bytes", "values"), ("u8", "borrowed")):
                    continue
                # A specialized [T] is a typed view. Only a literal [u8]
                # can expose Bytes, even when T happens to be u8.
                if mode == "borrowed" and target.template:
                    ref = next(group.args[-1] for group in target.node.args[1].args
                               if any(n.text == name for n in group.args[:-1]))
                    if program.source(target, ref) != "u8":
                        continue
            path = next((p for p in (origin(q, scope) for q in shows(arg))
                         if p and (arg.ty in BYTE_STORAGE or p[0] in byte_owners)), ())
            if not path:
                continue
            outputs = [ty for _, ty, mode in target.params if mode in WRITES] if target else []
            if node.kind == "indirect_call" or any(map(keeps, (node.ty, *outputs))):
                program.reject(fn, arg, "byte_loan", "this call could keep borrowed storage as immutable Bytes",
                               owner=path[0])

    for fn in program.functions.values():
        loans = {name for name, _, mode in fn.params if mode in ("borrowed", "shared", *WRITES)}
        slices = {name: ty for name, ty, mode in fn.params if mode == "exclusive_slice"}
        byte_owners = {name for name, ty, _ in fn.params if ty in BYTE_STORAGE or slices.get(name) == "u8"}
        visit(fn.body, Scope())
        views += check_views(program, fn)
    return {"moves": moves, "named_views": views}
