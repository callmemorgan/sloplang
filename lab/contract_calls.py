"""Check call boundaries, mutable loans, recursive descent and modeled operations."""

from dataclasses import replace


class Calls:
    def equation(self, fn, actual):
        """The value that a checked equation gives for these arguments."""
        # The definition was checked for all allowed inputs. As at an ordinary
        # call, reuse its definedness proof when substituting the arguments.
        previous = self.scope
        self.scope = fn
        try:
            return self.expr(self.program.equations.values[fn.symbol], actual, None, old=actual)
        finally:
            self.scope = previous

    def measure(self, fn, env, guard=None):
        previous = self.scope
        self.scope = fn
        try:
            term = fn.measures[0].args[0]
            return self.integer(self.expr(term, env, None, logic=guard), term)
        finally:
            self.scope = previous

    def frame_check(self, target, rank, site, path):
        if self.fn.symbol in self.program.unused:
            return
        budget = self.program.frame_budget
        advice = ""
        if target.symbol in self.program.definitions:
            advice = f". Compute it with a loop in a second function that promises out=={target.base}(..)"
            if target is self.fn:
                advice = f", because pub lets any code call it{advice} and leave pub out here"
        self.prove(self.ops.Implies(path, rank < budget), site, "recursion_limit",
                   f"{target.name} needs an initial rank below {budget} for this target{advice}",
                   callee=target.name, outcome={"rank": rank}, frames=budget,
                   contract_file=self.program.paths[target.file],
                   goal=self.program.source(target, target.measures[0]))

    def induction_call(self, node, target, actual, path):
        group = self.program.recursive.get(target.symbol)
        if group is None:
            return
        rank = self.measure(target, actual)
        if self.fn.symbol in group:
            # Prove descent before importing the callee's postcondition.
            self.prove(self.ops.Implies(path, self.ops.And(0 <= rank, rank < self.rank)), node,
                       "recursive_decrease", "a recursive call must decrease the measure",
                       callee=target.name, args=actual, outcome={"before": self.rank, "after": rank},
                       contract_file=self.program.paths[target.file],
                       goal=self.program.source(target, target.measures[0]))
        elif self.program.frame_budget:
            self.frame_check(target, rank, node, path)

    def callee(self, node, env):
        """A local, payload or ghost that holds a function hides any function or operator of that name.

        The compiler resolves the calls in a contract without looking at these bindings.
        """
        name = node.args[0].text
        if isinstance(env.get(name), static_calls.Reference) and id(node) not in self.program.equations.choices:
            self.unsupported(node, f"a call through {name}, which holds a function here,")

    def byte_call(self, node, args):
        name = node.args[0].text
        if name == "widen" and len(args) == 1:
            return self.integer(args[0], node)
        if args and isinstance(args[0], Slice) and args[0].element == "u8":
            if name == "is_ascii" and len(args) == 1:
                return byte_logic.is_ascii(self.ops, args[0])
            if name == "ascii_eq" and len(args) == 2:
                return byte_logic.ascii_equal(self.ops, args[0], self.require_bytes(args[1], node))
            if name == "contains" and len(args) == 2:
                return byte_logic.contains(self.ops, args[0], self.integer(args[1], node))
            if (name == "starts_with" and len(args) == 3
                    and isinstance(args[2], Slice) and args[2].element == "u8"):
                return byte_logic.starts_with(self.ops, args[0], self.integer(args[1], node), args[2])
        self.reject(node, "contract_type", f"invalid arguments to {name}")

    def storage_operation(self, node, env, path, op):
        if op == "new":
            item = storage.element(node.ty)
            labels = self.element_labels(item, node)
            zero = self.ops.IntVal(0)
            data = (self.columns(item, node, empty=True) if item in self.program.records else
                    self.ops.K(self.ops.IntSort(), zero))
            return Slice(item, data, zero, zero, [], labels=labels)
        if op == "move":
            # Native move checking consumes the binding. All reads of the
            # new name see the transferred contents. No copy of data occurs.
            return self.expr(node.args[1], env, path)
        if node.kind == "method":
            receiver, _, *args = node.args
        else:
            _, receiver, *args = node.args
        if op in ("len", "view", "snapshot"):
            view = self.expr(receiver, env, path)
            if not isinstance(view, Slice):
                self.unsupported(receiver, "this vector receiver")
            if op == "len":
                return view.length
            if op == "snapshot":
                maximum = storage.snapshot_limit(self.program.bounds)
                self.prove(self.ops.Implies(self.active(path), view.length <= maximum), node, "storage_limit",
                           "a byte snapshot may exceed the target allocation limit",
                           outcome={"length": view.length, "limit": self.ops.IntVal(maximum)})
            return view
        place = self.path(receiver)
        operands = [self.expr(arg, env, path) for arg in args]
        # Runtime helpers take the current owner after evaluating the other
        # operands. A propagation in an operand can skip this mutation.
        view = env
        for name in place:
            view = view[name]
        if not isinstance(view, Slice):
            self.unsupported(receiver, "this vector receiver")
        if view.fixed and op != "set":
            self.unsupported(node, "a change to the length of a writable slice")
        if op == "extend":
            self.require_bytes(operands[0], node)
        if view.labels and op in ("set", "push"):
            operands[-1] = static_calls.require(self, operands[-1], view.element, node).tag
        updated, result = storage.change(self.ops, view, op, operands, self.active(path), self.prove, node,
                                         self.program.storage["element_limits"])
        if op in ("pop", "swap_remove"):
            result = view.decode(result)
        update(env, place, updated)
        return result

    def preconditions(self, node, target, actual, path):
        for clause in target.pre:
            self.prove(self.ops.Implies(path, self.predicate(clause, actual, owner=target)), node, "precondition",
                       f"call may violate {target.name}'s precondition", args=actual,
                       callee=target.name, contract_file=self.program.paths[target.file],
                       goal=self.program.source(target, clause))

    def call(self, node, env, path):
        op = storage.operation(node)
        if op:
            return self.storage_operation(node, env, path, op)
        name, *args = node.args
        symbol = name.text
        if symbol in self.program.operations:
            from . import effect_logic
            return effect_logic.call(self, node, env, path)
        if symbol in storage.CONSTRUCTORS:
            return self.arena_handle(node, args, env, path)
        if symbol == "usize_max":
            return self.ops.IntVal(self.program.bounds["usize"][1])
        if symbol == "assert":
            # Evaluate both arguments in source order, including effects and
            # early exits. Only paths that reach the call owe the assertion.
            condition, message = args
            ok = self.boolean(self.expr(condition, env, path), condition)
            self.require_bytes(self.expr(message, env, self.active(path)), message)
            fact = self.ops.Implies(self.active(path), ok)
            self.prove(fact, node, "assertion", "the runtime assertion may fail",
                       goal=self.program.source(self.fn, condition))
            self.add(fact)
            return None
        if worker := chunk_logic.visitor(node):
            return chunk_logic.fold(self, node, env, path, worker)
        if symbol in output_logic.WRITERS:
            actual = [self.expr(arg, env, path) for arg in args]
            channel = output_logic.destination(symbol)
            part = actual[0]
            if symbol in ("write_num", "print_num"):
                part = output_logic.decimal(self.ops, self.literal(b""), part)
            elif symbol == "write_byte":
                part = output_logic.single(self.ops, self.literal(b""), part)
            elif symbol == "report_error":
                part = byte_logic.concat(self.ops, part, self.literal(b" at byte "))
                part = byte_logic.concat(self.ops, part, output_logic.decimal(self.ops, self.literal(b""), actual[1]))
            if symbol in ("print_num", "print_line", "err_line", "report_error"):
                part = byte_logic.concat(self.ops, part, self.literal(b"\n"))
            env[channel] = byte_logic.concat(self.ops, env[channel], self.require_bytes(part, node))
            return None
        if symbol in byte_logic.PRIMITIVES:
            actual = [env["self"]] if node.kind == "implicit_call" else []
            actual.extend(self.expr(arg, env, path) for arg in args)
            if symbol == "narrow":
                value = self.integer(actual[0], node)
                self.range_check(node, value, path)
                return value
            if symbol == "trailing_zeros":
                return self.words.low(self.integer(actual[0], node))
            if symbol in byte_logic.SEARCHES | byte_logic.MARKS:
                view, start, *terms = actual
                path = self.active(path)
                self.prove(self.ops.Implies(path, self.ops.And(0 <= start, start <= view.length)),
                           node, "out_of_bounds", "search offset may be outside the byte string",
                           outcome={"offset": start, "length": view.length})
                if symbol in byte_logic.MARKS:
                    return self.words.given(byte_logic.marks(self.ops, symbol, view, start, *terms), view.start+start)
                result = self.fresh("usize", node)
                self.add(self.ops.Implies(path, byte_logic.search(self.ops, symbol, view, start, terms, result)))
                return result
            return self.runtime_predicate(self.byte_call(node, actual), node)
        if symbol in self.program.bounds and len(args) == 1:
            value = self.integer(self.expr(args[0], env, path), args[0])
            self.range_check(node, value, path)
            return value
        if symbol in self.program.markers and not args and symbol == node.ty:
            return Marker(symbol)
        if symbol in self.program.records:
            record = self.program.layouts[symbol]
            if record.private and self.fn.file != record.file:
                self.reject(name, "private_constructor", "only the defining module can construct this record")
            value = data_types.Product(symbol, {field: self.expr(arg, env, path)
                                                for field, arg in zip(self.program.records[symbol], args, strict=True)})
            rule = record.invariant
            if rule:
                self.prove(self.ops.Implies(self.active(path), self.predicate(rule, value, owner=record)),
                           node, "record_invariant",
                           f"construction can violate the invariant of {record.name}",
                           record=record.name, goal=self.program.source(record, rule), outcome=value)
            return value
        target = self.program.functions.get(symbol)
        if target is None:
            self.unsupported(name, f"call to {symbol}")
        if node.kind == "implicit_call":
            args.insert(0, None)
        # Eager arguments run once from left to right. A plain argument
        # retains its earlier value even if a later one changes its source.
        # A mutable loan freezes its place through the rest of this call.
        actual, writes = {}, {}
        for (param, ty, mode), arg in zip(target.params, args, strict=True):
            if mode in WRITABLE:
                place = ["self"] if arg is None else self.path(arg.args[0] if self.lends_range(arg, mode) else arg)
                value = self.place(env, place)
                if mode == "exclusive_slice":
                    lent = self.lend(arg, ty, value, env, path)
                    for previous, (other, _) in writes.items():
                        if other == place:
                            prior = actual[previous]
                            apart = self.ops.Or(prior.length == 0, lent.length == 0,
                                                prior.start + prior.length <= lent.start,
                                                lent.start + lent.length <= prior.start)
                            self.prove(self.ops.Implies(self.active(path), apart), arg or node,
                                       "loan_conflict", "writable slice arguments may overlap")
                    actual[param] = lent
                elif isinstance(value, Slice) and value.fixed:
                    # The callee could change the length of its own vector.
                    self.unsupported(arg or node, "a writable slice in place of a vector")
                else:
                    actual[param] = value
                writes[param] = place, value
            else:
                actual[param] = env["self"] if arg is None else self.expr(arg, env, path)
        for param, (place, value) in writes.items():
            # Native checking freezes a lent place until the call ends.
            if isinstance(value, Slice) and self.place(env, place) is not value:
                self.unsupported(node, "a write to an argument that is already lent")
        # Arguments run first. A ? in any of them can skip this call.
        return self.invoke(node, target, actual, writes, env, self.active(path))

    def arena_handle(self, node, args, env, path):
        """An arena owns these allocations. An owning record copies only the handle."""
        symbol = node.args[0].text
        if node.ty != storage.CONSTRUCTORS[symbol] or len(args) != int(symbol == "words"):
            self.unsupported(node, "a mismatched handle constructor")
        if args:
            count = self.integer(self.expr(args[0], env, path), args[0])
            limit = storage.limit(self.program.bounds, "usize")
            self.prove(self.ops.Implies(self.active(path), count <= limit), node, "storage_limit",
                       "the word array may exceed the target allocation limit",
                       outcome={"length": count, "limit": self.ops.IntVal(limit)})
        return storage.HANDLES[node.ty]

    @staticmethod
    def place(env, path):
        for key in path:
            env = env[key]
        return env

    @staticmethod
    def lends_range(arg, mode):
        return (mode == "exclusive_slice" and arg.kind == "slice" and len(arg.args) == 3
                and arg.args[0].kind == "borrow_mut")

    def lend(self, arg, ty, value, env, path):
        """The elements that a call can write, as the callee sees them."""
        # The head of a loop finds the places that change by this node.
        borrows = arg is None or arg.kind == "borrow_mut" or self.lends_range(arg, "exclusive_slice")
        if not isinstance(value, Slice) or value.element != ty or not borrows:
            self.unsupported(arg or self.fn.node, "this writable slice argument")
        if arg is not None and self.lends_range(arg, "exclusive_slice"):
            bounds = [self.integer(self.expr(b, env, path), b) for b in arg.args[1:]]
            value = self.access(arg, value, bounds, path, None)
        return replace(value, literal=None, encoding=None, parts=(), fixed=True)

    def returned(self, before, lent, after):
        """Put the callee's contents back. Every element outside the loan keeps its value."""
        data = after.data
        start = after.start
        if lent.length is not before.length:
            i = self.ops.Int("lent_index")
            inside = self.ops.And(lent.start <= i, i < lent.start+lent.length)

            def restore(new, old):
                return self.ops.Lambda(i, self.ops.If(inside, new[i-lent.start], old[i]))
            data = storage.map_arrays(restore, data, before.data)
            start = before.start
        return replace(before, data=data, start=start, reads=[], literal=None, encoding=None, parts=())

    def invoke(self, node, target, actual, writes, env, path):
        self.preconditions(node, target, actual, path)

        self.induction_call(node, target, actual, path)
        if target.symbol in self.program.static.expressions or target.symbol in self.program.static.helpers:
            # A proved scalar expression has no abstract output to replay.
            return static_calls.substitute(self, target, actual)

        # Only these slots may change. Native checking has already established
        # that the mutable paths do not overlap, including nested fields.
        after = actual.copy()
        for param, ty, mode in target.params:
            if param in writes:
                after[param] = self.final(ty, mode, actual[param], node)
        if target.result != "Unit":
            after["out"] = self.fresh(target.result, node)
        self.add_streams(target, after, node)
        if self.program.effect_modules:
            self.files.abstract(target, after, node)
            self.files.invoke(target, after, path, node)
            self.workers.invoke(target, after, path)
        for clause in target.post:
            self.add(self.ops.Implies(path, self.predicate(clause, after, actual, owner=target)))
        if d := self.program.definitions.get(target.symbol):
            # Inside its own proof only the promises about smaller inputs are known.
            proved = target.symbol in self.program.equations.checked
            value = self.tables.value(d, actual, unfold=proved)
            limits = () if proved else definitions.bound(self, d, actual, after["out"])
            self.add(self.ops.Implies(path, self.ops.And(after["out"] == value, *limits)))
        # The result and final values are one outcome constrained by the
        # entire contract. Publish them only after taking the old snapshot.
        # update copies the record path, preserving earlier reads of it.
        results = {key: after[key] for key in writes}
        for param, _, mode in target.params:
            if param in writes:
                place, _ = writes[param]
                # Read the current contents so a second disjoint range
                # preserves the first writeback as well as the untouched gap.
                update(env, place, results[param] if mode == "exclusive" else
                       self.returned(self.place(env, place), actual[param], results[param]))
        for stream in self.program.output.writes[target.symbol]:
            results[stream] = after[stream]
            env[stream] = byte_logic.concat(self.ops, env[stream], after[stream])
        if "out" in after:
            results["out"] = after["out"]
        self.calls.append(Call(path, target, actual, results))
        return after.get("out")


# Load the shared types after the class so either module can be imported first.
from . import byte_logic, chunk_logic, data_types, definitions, output_logic, static_calls, storage
from .contracts import Call, Marker, Slice, WRITABLE, update
