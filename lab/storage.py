"""Vector operations on the resolved, loan-checked Slop tree."""

from dataclasses import dataclass, replace

if __package__:
    from .data_types import Product
    from .induction import preorder
else:
    from data_types import Product
    from induction import preorder


# Only the native compiler can introduce these reserved keys. A 0V key
# also appears on typed views. Inspect the producing expression to tell
# a new owner from a loan of existing storage.
BYTE_OPS = {"vec_push": "push", "vec_clear": "clear", "vec_extend": "extend",
            "vec_len": "len", "vec_view": "view", "view_bytes": "snapshot", "vec_bytes": "snapshot"}
BINDINGS = {"bind", "typed_bind", "mutable", "typed_mutable"}


def element(ty):
    if ty == "ByteVec":
        return "u8"
    return ty[2:] if ty.startswith("0V") else None


def limit(bounds, ty, functions=()):
    """slop_grow_array permits at most PTRDIFF_MAX bytes."""
    # Check this slot width against the C function pointer typedef at link time.
    lo, hi = bounds["usize" if ty in functions else ty]
    width = (hi - lo).bit_length() // 8
    return bounds["isize"][1] // width


def record_widths(elements, bounds, records):
    """Use natural alignment in declaration order. The C driver checks sizeof."""
    layouts = {"Bool": (1, 1)}
    for ty, (lo, hi) in bounds.items():
        size = (hi-lo).bit_length() // 8
        layouts[ty] = size, size

    def layout(ty):
        if ty not in layouts and ty in records:
            layouts[ty] = None  # Cycles and non-plain fields have no slot layout.
            size, alignment = 0, 1
            for field in records[ty].values():
                part = layout(field)
                if not part:
                    return None
                width, align = part
                size += -size % align + width
                alignment = max(alignment, align)
            layouts[ty] = size + -size % alignment, alignment
        return layouts.get(ty)

    return {ty: size[0] for ty in sorted(elements & records.keys()) if (size := layout(ty))}


@dataclass(frozen=True)
class Columns:
    """One integer array per scalar field, all indexed by the same slot."""
    ty: str
    fields: dict
    arrays: dict

    def __getitem__(self, index):
        return Product(self.ty, {k: a[index] != 0 if self.fields[k] == "Bool" else a[index]
                                 for k, a in self.arrays.items()})

    def leaves(self):
        for a in self.arrays.values():
            if isinstance(a, Columns):
                yield from a.leaves()
            else:
                yield a

    def describe(self, describe, size):
        # Join sparse exceptions by index, without enumerating a long slice.
        default, items = {}, {}
        for k, a in self.arrays.items():
            column = a.describe(describe, size) if isinstance(a, Columns) else describe(a)
            if "default" not in column:
                return {"len": size, "symbolic": True}
            flag = self.fields[k] == "Bool"
            default[k] = bool(column["default"]) if flag else column["default"]
            for i, v in column["items"]:
                items.setdefault(i, {})[k] = bool(v) if flag else v
        return {"len": size, "default": default, "items": [[i, default | v] for i, v in sorted(items.items())]}


def map_arrays(fn, data, other):
    """Lift a store, choice or change of origin to all fields together."""
    if not isinstance(data, Columns):
        return fn(data, other)
    if not isinstance(other, (Columns, Product)) or other.ty != data.ty:
        raise ValueError("incompatible vector element")
    fields = other.arrays if isinstance(other, Columns) else other
    return replace(data, arrays={k: map_arrays(fn, a, fields[k]) for k, a in data.arrays.items()})


def store(ops, data, index, value):
    def write(array, cell):
        if ops.is_bool(cell):
            cell = ops.If(cell, 1, 0)
        return ops.Store(array, index, cell)
    return map_arrays(write, data, value)


def snapshot_limit(bounds):
    # The C driver asserts the sizes of ptrdiff_t and SlByteBlock. Small
    # snapshots use a 16 KiB block and always fit the checked targets.
    return bounds["isize"][1] - 3 * (bounds["usize"][1].bit_length() // 8)


def operation(node):
    if node.kind == "method":
        return node.args[1].text
    if node.kind == "call":
        name = node.args[0].text
        if name == "byte_vec" or name.startswith("0V"):
            return "new"
        if name == "move":
            return "move"
        return BYTE_OPS.get(name)
    return None


def profile(functions, bounds, records, results, static_types=()):
    elements = {elt for fields in records.values() for ty in fields.values() if (elt := element(ty))}
    elements.update(elt for fields in results.values() for ty in fields if (elt := element(ty)))
    operations, owned = set(), bool(elements)
    for fn in functions:
        slices = {name for name, _, mode in fn.params if mode == "exclusive_slice"}
        # Writable slices use the vector helpers for their bounds and stores.
        elements.update(ty for _, ty, mode in fn.params
                        if mode == "exclusive_slice" or mode == "borrowed" and (ty in static_types or ty in records))
        for ty in (fn.result, *(ty for _, ty, _ in fn.params)):
            if item := element(ty):
                elements.add(item)
                owned = True
        for n in preorder(fn.body):
            op = operation(n)
            if op:
                operations.add(op)
                owned = owned or op != "set" or n.args[0].args[0].text not in slices
            # The native type key of a named subrange also starts with
            # 0V. It borrows existing elements. An actual vector owner
            # or operation elsewhere still selects the storage model.
            if op or (n.kind in BINDINGS and n.args[-1].kind != "slice"):
                if item := element(n.ty):
                    elements.add(item)
                    owned = True
                if n.kind == "method" and (item := element(n.args[0].ty)):
                    elements.add(item)
    if not elements and not operations:
        return None
    stored = sorted(elements.intersection(static_types))
    report = {"element_limits": {k: limit(bounds, k, static_types) for k in sorted(elements)
                                  if k in bounds or k in static_types},
              "operations": sorted(operations), "loans": "native",
              "requires_successful_allocation": bool(operations & {"push", "extend", "snapshot"})}
    if widths := record_widths(elements, bounds, records):
        report["record_widths"] = widths
        report["element_limits"].update({k: bounds["isize"][1] // size for k, size in widths.items()})
    if stored:
        report["function_elements"] = stored
    if not owned:
        report["slices_only"] = True
    if "snapshot" in operations:
        report["snapshot_limit"] = snapshot_limit(bounds)
    return report


def verify_model(bits, evidence=None, *, lent=False):
    if __package__:
        from . import prove_vector
    else:
        import prove_vector
    # This also runs on a proof cache hit. The model covers arithmetic on
    # slots and byte offsets. C operations and the allocator remain trusted.
    if prove_vector.source_digest() != prove_vector.HELPERS:
        raise ValueError("review changed vector helpers and their model")
    goals = prove_vector.byte_arithmetic(evidence) + prove_vector.check_width(bits, evidence)["goals"]
    if lent:  # Only then can a function write through a range.
        goals += prove_vector.range_arithmetic(evidence)
    return {"runtime_helpers_sha256": prove_vector.HELPERS, "arithmetic_checks": len(goals)}


def extend(ops, data, length, view):
    """Overwrite just the appended region, including nonzero source offsets."""
    if view.literal is not None and len(view.literal) <= 128:
        for i, byte in enumerate(view.literal):
            data = ops.Store(data, length+i, byte)
        return data
    i = ops.Int("extend_index")
    return ops.Lambda(i, ops.If(i < length, data[i], view.data[view.start + (i-length)]))


def change(ops, view, op, args, guard, prove, node, limits):
    """Each version is immutable, so old values and copies retain their cells."""
    size = view.length
    zero = ops.IntVal(0)
    data = view.data
    result = None
    if op in ("push", "extend"):
        extra = ops.IntVal(1) if op == "push" else args[0].length
        maximum = limits[view.element]
        prove(ops.Implies(guard, size + extra <= maximum), node, "storage_limit",
              "the vector may exceed the target allocation limit",
              outcome={"length": size, "additional": extra, "limit": ops.IntVal(maximum)})
        if op == "push":
            data = store(ops, data, size, args[0])
        else:
            data = extend(ops, data, size, args[0])
        size = size + extra
    elif op == "set":
        i, value = args
        prove(ops.Implies(guard, ops.And(0 <= i, i < size)), node, "out_of_bounds",
              f"replacement index may be outside the {'slice' if view.fixed else 'vector'}",
              outcome={"length": size, "index": i})
        data = store(ops, data, i, value)
    elif op == "pop":
        prove(ops.Implies(guard, size > 0), node, "empty_pop", "the vector may be empty",
              outcome={"length": size})
        size = size-1
        result = data[size]
    elif op == "clear":
        size = zero
    else:
        raise ValueError("invalid operation on a vector")
    return replace(view, data=data, length=size, literal=None, encoding=None, parts=()), result
