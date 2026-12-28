"""Build and inspect symbolic inputs, results, slices and data constructors."""

from dataclasses import replace
import operator


class SymbolicValues:
    def element_labels(self, ty, site):
        if ty in SLICE_ELEMENTS or ty in (self.program.storage or {}).get("record_widths", {}):
            return ()
        static = self.program.static
        if ty not in static.types:
            self.unsupported(site, f"vector element {ty}")
        if not static.targets[ty]:
            self.unsupported(site, "a vector of functions without any stored targets")
        return static.labels[ty][:len(static.targets[ty])]

    def columns(self, ty, site, *, empty=False):
        """Check all field bounds and record rules at the same arbitrary index."""
        fields = self.program.records[ty]
        arrays = {}
        for key, field in fields.items():
            if field in self.program.records:
                arrays[key] = self.columns(field, site, empty=empty)
            elif empty:
                arrays[key] = self.ops.K(self.ops.IntSort(), self.ops.IntVal(0))
            else:
                self.serial += 1
                if self.serial > 4096:
                    self.reject(site, "proof_limit", "too many symbolic values")
                arrays[key], typed = self.cells(field, (), site)
                self.add(*typed)
        data = storage.Columns(ty, fields, arrays)
        owner = self.program.layouts[ty]
        if not empty and owner.invariant:
            i = self.ops.Int("cell")
            self.add(self.ops.ForAll(i, self.predicate(owner.invariant, data[i], owner=owner)))
        return data

    def cells(self, ty, labels, site):
        """Arbitrary contents, once the length and place are known."""
        if ty in self.program.records:
            return self.columns(ty, site), ()
        data = self.ops.Array(f"slice{self.serial}", self.ops.IntSort(), self.ops.IntSort())
        self.tables.elements[f"slice{self.serial}"] = ty
        if self.program.quantified and not labels:
            lo, hi = (0, 1) if ty == "Bool" else self.program.bounds[ty]
            i = self.ops.Int("cell")
            return data, (self.ops.ForAll(i, self.ops.And(lo <= data[i], data[i] <= hi)),)
        return data, ()

    def rewritten(self, view, site):
        """The same elements after somebody wrote to any of them.

        The length stays the very same term. No contract or invariant has
        to say that it is unchanged. Count from zero, so that a claim about
        every element does not carry the offset of a lent range.
        """
        self.serial += 1
        if self.serial > 4096:
            self.reject(site, "proof_limit", "too many symbolic values")
        data, typed = self.cells(view.element, view.labels, site)
        self.add(*typed)
        return replace(view, data=data, start=self.ops.IntVal(0), reads=[], literal=None, encoding=None, parts=())

    def final(self, ty, mode, before, site):
        """Any value that a call can leave in a writable parameter."""
        return self.rewritten(before, site) if mode == "exclusive_slice" else self.fresh(ty, site)

    def parameter(self, name, ty, mode, site):
        """Any argument that a caller can pass."""
        if mode in ("borrowed", "exclusive_slice"):
            value = self.borrowed(ty, site)
            if mode == "borrowed":
                return value
            self.locals[name] = "0V"+ty
            return replace(value, start=self.ops.IntVal(0), fixed=True)
        if mode == "exclusive":
            self.locals[name] = ty
        return self.fresh(ty, site)

    def element_limit(self, ty):
        if ty in self.program.records:
            return self.program.storage["element_limits"][ty]
        return storage.limit(self.program.bounds, ty, self.program.static.types)

    def borrowed(self, ty, site, *, owner=False):
        labels = self.element_labels(ty, site)
        length = self.fresh("usize", site)
        start = self.ops.Int(f"start{self.serial}")
        self.tables.starts.add(f"start{self.serial}")
        data, typed = self.cells(ty, labels, site)
        self.add(start == 0)
        # Only typed vector storage has the slop_grow_array size bound.
        # Byte strings include files, stdin, literals and subranges.
        if ty != "u8" or owner:
            self.add(length <= self.element_limit(ty))
        self.add(*typed)
        return Slice(ty, data, start, length, [], labels=labels)

    def literal(self, data):
        if data not in self.literals:
            self.literals[data] = Slice("u8", byte_logic.literal_array(self.ops, data), self.ops.IntVal(0),
                                        self.ops.IntVal(len(data)), [], data)
        return self.literals[data]

    def trace(self, site):
        # A trace can span several writes and may exceed a single usize.
        # Its length is a nonnegative mathematical integer.
        self.serial += 1
        if self.serial > 4096:
            self.reject(site, "proof_limit", "too many symbolic values")
        size = self.ops.Int(f"trace_length{self.serial}")
        data = self.ops.Array(f"trace{self.serial}", self.ops.IntSort(), self.ops.IntSort())
        self.tables.elements[f"trace{self.serial}"] = "u8"
        start = self.ops.Int(f"trace_start{self.serial}")
        i = self.ops.Int("trace_byte")
        self.add(start == 0, size >= 0, self.ops.ForAll(i, self.ops.And(0 <= data[i], data[i] <= 255)))
        return Slice("u8", data, start, size, [])

    def add_streams(self, fn, env, site):
        effects = self.program.output
        for stream in effects.used[fn.symbol]:
            env[stream] = self.trace(site) if stream in effects.writes[fn.symbol] else self.literal(b"")

    def fresh(self, ty, site):
        if ty == "Unit" and self.program.effect_modules:
            return None
        if ty in self.program.opaque:
            if ty.endswith("_Job"):
                return self.workers.job(ty, site)
            return data_types.Product(ty, {})
        if ty in storage.HANDLES:
            # A handle carries no logical state or identity. No proof can
            # infer what a second read through an alias would see.
            return storage.HANDLES[ty]
        if ty == "Bytes":
            return self.borrowed("u8", site)
        if item := storage.element(ty):
            return self.borrowed(item, site, owner=True)
        if ty in self.program.options:
            _, element = self.program.options[ty]
            return Option(ty, self.fresh("Bool", site), self.fresh(element, site))
        if ty in self.program.results:
            success, error = self.program.results[ty]
            return Outcome(self.fresh("Bool", site), self.fresh(success, site), self.fresh(error, site))
        if ty in self.program.records:
            value = data_types.Product(ty, {k: self.fresh(t, site) for k, t in self.program.records[ty].items()})
            # Inputs and results of already checked calls are well-formed.
            # Private fields cannot be lent for mutation. Every construction
            # in every body must establish this property under its path guard.
            owner = self.program.layouts[ty]
            rule = owner.invariant
            if rule:
                # Check definedness on arbitrary fields once, before the
                # invariant itself can establish a bound on those fields.
                defining = self.fn is owner
                if defining:
                    self.initial = value
                self.add(self.predicate(rule, value, owner=owner, check_reads=defining))
            return value
        self.serial += 1
        if self.serial > 4096:
            self.reject(site, "proof_limit", "too many symbolic values")
        name = f"v{self.serial}"
        if ty in self.program.static.types:
            return self.program.static.arbitrary(self, site, ty, name)
        if ty in self.program.markers:
            return Marker(ty)
        if ty in self.program.unions:
            cases = self.program.unions[ty]
            tag = self.ops.Int(name)
            self.add(0 <= tag, tag < len(cases))
            return Union(ty, tag, {k: self.fresh(t, site) if t else None for k, t in cases.items()})
        if ty == "Bool":
            return self.ops.Bool(name)
        if ty not in self.program.bounds:
            self.unsupported(site, f"type {ty}")
        if ty == "u64" and self.words.sets:
            return self.words.variable(name)
        x = self.ops.Int(name)
        lo, hi = self.program.bounds[ty]
        self.add(lo <= x, x <= hi)
        return x

    def boolean(self, value, node):
        if not self.ops.is_bool(value):
            self.reject(node, "expected_bool", "expected a Boolean condition")
        return value

    def integer(self, value, node):
        if not self.ops.is_int(value):
            self.reject(node, "expected_integer", "expected an integer")
        return value

    def field(self, env, name):
        if isinstance(env, Slice) and name.text == "len":
            return env.length
        if not isinstance(env, dict) or name.text not in env:
            self.reject(name, "unknown_name", f"unknown name {name.text}")
        return env[name.text]

    def path(self, node):
        if node.kind in ("variable", "field", "length", "borrow_mut"):
            return [arg.text for arg in node.args]
        if node.kind == "project":
            return self.path(node.args[0]) + [node.args[1].text]
        self.reject(node, "expected_place", "expected a variable or record field")

    def payload_equal(self, ty, left, right, node):
        # The enclosing union establishes one concrete layout on both
        # sides. Do not infer nominal record types from field spellings.
        if ty in self.program.opaque:
            self.unsupported(node, "equality on an opaque handle")
        if ty in self.program.bounds or ty == "Bool":
            return self.words.compare(operator.eq, left, right)
        if ty in self.program.static.types:
            return static_calls.require(self, left, ty, node).tag == static_calls.require(self, right, ty, node).tag
        if ty == "Bytes":
            return byte_logic.equal(self.ops, left, right)
        if ty in self.program.markers:
            return self.ops.BoolVal(True)
        if ty in self.program.unions:
            return self.union_equal(left, right, node)
        if ty in self.program.options:
            return self.option_equal(left, right, node)
        if ty in self.program.records:
            return self.ops.And(*(self.payload_equal(t, left[k], right[k], node)
                            for k, t in self.program.records[ty].items()))
        if ty in self.program.results:
            ok, err = self.program.results[ty]
            return self.ops.And(left.ok == right.ok,
                          self.ops.If(left.ok, self.payload_equal(ok, left.success, right.success, node),
                                self.payload_equal(err, left.error, right.error, node)))
        self.unsupported(node, "equality on this variant payload")

    def union_equal(self, left, right, node):
        if not isinstance(right, Union) or left.ty != right.ty:
            self.reject(node, "contract_type", "expected the same tagged union")
        tests = [left.tag == right.tag]
        for i, (name, ty) in enumerate(self.program.unions[left.ty].items()):
            if ty is None:
                continue
            if any(self.ops.is_int_value(tag) and tag.as_long() != i for tag in (left.tag, right.tag)):
                continue
            equal = self.payload_equal(ty, left.slots[name], right.slots[name], node)
            tests.append(self.ops.Implies(left.tag == i, equal))
        return self.ops.And(*tests)

    def type_reference(self, ref):
        """Resolve a written type against the definition, never the caller."""
        if ref.kind == "NAME":
            if isinstance(self.scope, Function):
                for param, key, _ in self.scope.substitution:
                    if param == ref.text:
                        return key
            if ref.text in self.program.bounds or ref.text in ("Unit", "Bool", "Bytes"):
                return ref.text
            visible = self.program.types.visible[self.scope.file].get(ref.text)
            if visible in self.program.records or visible in self.program.unions or visible in self.program.markers:
                return visible
        elif ref.kind == "type_apply":
            base = ref.args[0].text
            owner = self.program.types.visible[self.scope.file].get(base)
            arguments = tuple(self.type_reference(x) for x in ref.args[1:])
            if base == "Result":
                for ty, types in self.program.results.items():
                    if tuple(types) == arguments:
                        return ty
            elif owner is not None:
                return self.application(owner, arguments, ref)
        self.reject(ref, "contract_type", "expected an in-scope concrete type")

    def application(self, owner, arguments, site):
        ty = self.program.types.applications.get((owner, arguments))
        if ty is None:
            ty = next((key for key, (decl, element) in self.program.options.items()
                       if decl == owner and arguments == (element,)), None)
        if ty is None:
            self.reject(site, "contract_type", "no checked instance has these type arguments")
        return ty

    def constructor_type(self, owner, head, expected):
        if head.kind == "type_apply":
            args = tuple(self.type_reference(n) for n in head.args[1:])
            return self.application(owner, args, head)
        if owner in self.program.unions or owner in self.program.records:
            return owner
        if expected is None:
            self.reject(head, "ambiguous_constructor",
                        "supply type arguments or compare with a value of the expected type")
        if self.program.types.family(expected) != owner:
            self.reject(head, "contract_type", "constructor belongs to a different declaration")
        return expected

    def check_payload(self, element, payload, node):
        if element == "Bool":
            self.boolean(payload, node)
        elif element in self.program.bounds:
            self.integer(payload, node)
        elif element in self.program.static.types:
            static_calls.require(self, payload, element, node)
        elif element == "Bytes":
            self.require_bytes(payload, node)
        elif element in self.program.unions or element in self.program.options or element in self.program.records:
            if not isinstance(payload, (Union, Option, data_types.Product)) or payload.ty != element:
                self.reject(node, "contract_type", "expected the declared payload type")
        elif element in self.program.markers:
            if not isinstance(payload, Marker) or payload.symbol != element:
                self.reject(node, "contract_type", "expected an overflow marker")
        else:
            self.unsupported(node, "this constructor payload in a contract")

    def logical_constructor(self, node, env, expected, evaluate):
        head = node.args[0]
        label = head.args[0].text if head.kind == "type_apply" else head.text
        if label in env or label in ("old", "trunc_div", "trunc_rem"):
            return None
        file = self.scope.file
        owner = self.program.constructors[file].get(label)
        if owner:
            ty = self.constructor_type(owner, head, expected)
            return self.construct_union(ty, label, node, evaluate, True)
        owner = self.program.types.visible[file].get(label)
        if (node.kind == "call" and owner is not None and
                (owner in self.program.records or owner in self.program.types.named[file] and
                 owner in self.program.types.families)):
            ty = self.constructor_type(owner, head, expected)
            record = self.program.layouts.get(ty)
            if record is None or record.private:
                self.unsupported(node, "a private constructor in a contract")
            fields = self.program.records[ty]
            if len(fields) != len(node.args)-1:
                self.reject(node, "contract_type", "wrong number of record fields")
            result = data_types.Product(ty, {})
            for (key, element), arg in zip(fields.items(), node.args[1:], strict=True):
                result[key] = evaluate(arg, want=element)
                self.check_payload(element, result[key], arg)
            return result
        return None

    def construct_union(self, ty, label, node, evaluate, logical):
        cases = self.program.unions[ty]
        element = cases[label]
        if len(node.args) != (2 if element else 1):
            self.reject(node, "contract_type", f"wrong number of arguments for {label}")
        payload = evaluate(node.args[1], want=element) if element else None
        if logical and element:
            self.check_payload(element, payload, node)
        slots = {k: payload if k == label else self.fresh(t, node) if t else None for k, t in cases.items()}
        return Union(ty, self.ops.IntVal(tuple(cases).index(label)), slots)

    def option_owner(self, ty, node):
        owner, _ = self.program.options[ty]
        if self.program.visible_option[self.scope.file] != owner:
            self.reject(node, "option_scope", "import the matching Option type to use its constructors")

    def option_equal(self, left, right, node):
        if not isinstance(right, Option) or left.ty != right.ty:
            self.reject(node, "contract_type", "expected the same Option specialization")
        tag = left.present == right.present
        if self.ops.is_false(left.present) or self.ops.is_false(right.present):
            return tag
        _, element = self.program.options[left.ty]
        equal = self.payload_equal(element, left.payload, right.payload, node)
        return self.ops.And(tag, self.ops.Implies(left.present, equal))

    def proof_slice(self, value, element, node, guard, target, name):
        if not isinstance(value, Slice) or value.element != element:
            self.reject(node, "contract_type", f"expected a read-only [{element}] argument to {target.name}")
        if guard is not None:
            # Logical byte strings (e.g. concat or an output trace) can be
            # longer than any runtime argument. Establish the same bounds
            # that the helper's proof assumed at entry.
            limit = (self.program.bounds["usize"][1] if element == "u8"
                     else self.element_limit(element))
            fits = self.ops.And(0 <= value.length, value.length <= limit)
            self.prove(self.ops.Implies(guard, fits), node, "contract_range",
                       f"argument {name} to {target.name} may be too long",
                       callee=target.name, outcome={"length": value.length, "limit": self.ops.IntVal(limit)})
        return value

    def require_bytes(self, value, node):
        if not isinstance(value, Slice) or value.element != "u8":
            self.reject(node, "contract_type", "expected a byte string")
        return value


# Load the shared types after the class so either module can be imported first.
from . import byte_logic, data_types, static_calls, storage
from .contracts import Function, Marker, Option, Outcome, SLICE_ELEMENTS, Slice, Union
