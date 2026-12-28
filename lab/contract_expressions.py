"""Evaluate guarded machine expressions and mathematical contract expressions."""


class Expressions:
    def claim(self, clause, env, old, *, guard=None):
        """A claim to prove. An all(..) that has to hold can speak about one arbitrary index instead."""
        self.polarity = 1 if definitions.uses(self.program, clause) else None
        try:
            return self.predicate(clause, env, old, guard=guard)
        finally:
            self.polarity = None

    def predicate(self, clause, env, old=None, *, check_reads=False, owner=None, guard=None):
        # Establish totality once at the declaration, including for arbitrary
        # well-typed outputs. Calls can then substitute under their own guards.
        guard = self.ops.BoolVal(True) if check_reads else guard
        # Only facts written in this body see its proof bindings. A
        # callee's contract must never capture a name from the caller.
        if clause.kind in PROOF_ONLY and self.ghosts:
            env = env | self.ghosts
        # A substituted contract still sees its defining module's constructors.
        previous = self.scope
        self.scope = owner or self.fn
        try:
            return self.boolean(self.expr(clause.args[0], env, None, old, guard), clause)
        finally:
            self.scope = previous

    def expr(self, node, env, path, old=None, logic=None, expected=None):
        # None is contract logic. A Boolean guard (even false) is machine code.
        k, a = node.kind, node.args
        if path is not None:
            self._check_type(node)

        # Keep recursive calls here. An extra frame per operand can exhaust
        # the Python stack before reaching the compiler's tree depth limit.
        evaluate = self._operands(node, env, path, old, logic)
        if path is None and k in ("call", "proof_call"):
            self.callee(node, env)
        if k == "proof_call" and path is None:
            return proof_calls.apply(self, node, evaluate, logic)
        if k == "function_ref" and path is not None:
            return self.program.static.reference(self, node, node.ty)
        if k == "indirect_call" and path is not None:
            return static_calls.invoke(self, node, env, path, merge)
        if k == "string":
            return self.literal(byte_logic.decode_literal(a[0].text))
        if k == "number":
            digits = a[0].text.lstrip("0") or "0"
            if len(digits) > 20 or int(digits) >= 2**64:
                self.reject(node, "literal_out_of_range", "integer literal exceeds u64")
            return self.ops.IntVal(digits)
        if bit_logic.operation(node):
            return self.bitwise(node, path, logic, evaluate)
        if k == "minus":
            operand = self.integer(evaluate(a[0]), a[0])
            if a[0].kind == "number":
                # The native checker accepts MIN as one signed literal.
                return self.ops.IntVal(-operand.as_long())
            value = -operand
            if path is not None:
                self.range_check(node, value, path)
            return value
        if k in ("yes", "no"):
            return self.ops.BoolVal(k == "yes")

        # Native constructors have already been resolved. In a contract
        # the opposite side of an equality supplies the specialization.
        choice = node.ty if path is not None else expected
        if k in ("variable", "call"):
            if path is None:
                logical = self.logical_constructor(node, env, choice, evaluate)
                if logical is not None:
                    return logical
            elif choice in self.program.unions:
                prefix = f"{self.program.union_decls[choice].file}_"
                name = a[0].text
                label = name.removeprefix(prefix)
                if name.startswith(prefix) and label in self.program.unions[choice]:
                    return self.construct_union(choice, label, node, evaluate, False)
            option = self._option_constructor(node, env, path, choice)
            if option is not None:
                choice, element, some = option
                payload = evaluate(a[1], want=element) if some else self.fresh(element, node)
                if path is None and some:
                    self.check_payload(element, payload, node)
                return Option(choice, self.ops.BoolVal(some), payload)

        if k == "variable":
            if path is None and node.text and a[0].text not in env and expected in self.program.static.types:
                return self.program.static.reference(self, node, expected)
            if path is not None and node.ty in self.program.markers and a[0].text == node.ty:
                return Marker(node.ty)
            return self.field(env, a[0])
        if k == "try" and path is not None:
            return self.propagate(node, evaluate(a[0]), path, env)
        if k in ("slice", "index", "slot_index"):
            base = self.field(env, a[0]) if a[0].kind == "NAME" else evaluate(a[0])
            bounds = [self.integer(evaluate(b), b) for b in a[1:]]
            return self.access(node, base, bounds, path, logic)
        if k in ("field", "length", "project"):
            if path is None and k == "field" and a[0].text not in env and a[1].text in ("min", "max"):
                name = a[0].text
                if isinstance(self.scope, Function):
                    name = next((key for p, key, _ in self.scope.substitution if p == name), name)
                if name in self.program.bounds:
                    lo, hi = self.program.bounds[name]
                    return self.ops.IntVal(lo if a[1].text == "min" else hi)
            base = evaluate(a[0]) if k == "project" else self.field(env, a[0])
            return self.field(base, a[1])

        if k == "call" and path is None:
            if id(node) in self.program.equations.choices:
                return proof_calls.dispatch(self, node, env, evaluate, logic)
            if a[0].text in OPERATORS and (self.program.declares(self.scope.file, a[0].text) or
                                           a[0].text in self.program.constructors[self.scope.file]):
                self.reject(node, "operator_shadow", f"in a contract, {a[0].text} is a built-in operator, not your own "
                            f"{a[0].text}. Rename yours")
            if a[0].text in self.program.bounds and len(a) == 2:
                ty = a[0].text
                arg = self.integer(evaluate(a[1]), a[1])
                return bit_logic.operand(self, arg, ty, node, logic)
            if self.program.effect_modules and a[0].text in worker_logic.PREDICATES:
                return self.workers.access(a[0].text[4:], [evaluate(arg) for arg in a[1:]], node, logic)
            if self.program.effect_modules and a[0].text in file_logic.PREDICATES:
                return self.files.predicate(node, env, evaluate)
            if a[0].text == "count_byte":
                self._check_count_byte(node)
                view = self.require_bytes(evaluate(a[1]), a[1])
                value = self.integer(evaluate(a[2]), a[2])
                if logic is not None:
                    self.prove(self.ops.Implies(logic, self.ops.And(0 <= value, value <= 255)), node,
                               "contract_range", "count_byte needs a byte from 0 through 255")
                return self.counts(self, view, value)
            if a[0].text == "concat":
                if len(a) < 3:
                    self.reject(node, "contract_type", "concat expects at least two byte strings")
                joined = self.literal(b"")
                for arg in a[1:]:
                    joined = byte_logic.concat(self.ops, joined, self.require_bytes(evaluate(arg), arg))
                return joined
            if a[0].text in ("byte", "decimal"):
                if len(a) != 2:
                    self.reject(node, "contract_type", f"{a[0].text} expects one integer")
                value = self.integer(evaluate(a[1]), a[1])
                return self._render_integer(node, value, logic)

            if a[0].text == "all":
                if (len(a) != 4 or a[3].kind != "lambda" or len(a[3].args) != 2
                        or a[3].args[0].kind != "NAME"):
                    self.reject(node, "contract_type", "expected all(lo,hi,|i| condition)")
                start = self.integer(evaluate(a[1]), a[1])
                end = self.integer(evaluate(a[2]), a[2])
                name, body, claim = self._bind_range(node, env, old, start, end)
                tables = self.tables
                i = self.ops.Int(name)
                inside = self.ops.And(start <= i, i < end)
                # If the claim fails, it fails for one index. Naming that one says the same.
                # Never lift a universal over an enclosing quantifier. Its
                # witness could depend on the enclosing index.
                free = self.polarity == 1 and all(tables.binders.values())
                tables.binders[name] = free
                if tables.limit is not None and not free and definitions.uses(self.program, body):
                    try:
                        return tables.every(start, end, name, claim)
                    finally:
                        del tables.binders[name]
                mark = tables.mark()
                value = claim(i, self.ops.And(logic, inside) if logic is not None else None)
                if free:
                    return self.ops.Implies(inside, value)
                del tables.binders[name]
                tables.release(mark)
                listed = self.words.listed(i, start, end, value)
                return self.ops.ForAll(i, self.ops.Implies(inside, value)) if listed is None else listed

            if a[0].text == "trailing_zeros":
                if len(a) != 2:
                    self.reject(node, "contract_type", "expected trailing_zeros(word)")
                return self.words.low(bit_logic.operand(self, self.integer(evaluate(a[1]), a[1]), "u64", a[1], logic))
            if a[0].text in byte_logic.PREDICATES or a[0].text == "widen":
                return self.byte_call(node, [evaluate(arg) for arg in a[1:]])
            if a[0].text in ("trunc_div", "trunc_rem") and len(a) == 3 and a[0].kind == "NAME":
                left = self.integer(evaluate(a[1]), a[1])
                right = self.integer(evaluate(a[2]), a[2])
                return self.divide(node, a[0].text, left, right, None, logic)
            if a[0].text != "old" or len(a) != 2:
                self.unsupported(node, "calls inside a contract")
            place, base, indexed, fields = self._old_place(node, env, old)
            if not indexed:
                return self.expr(place, old, None, logic=logic)
            view = self.field(old, base) if base.kind == "NAME" else self.expr(base, old, None, logic=logic)
            # The contents and each parameter in the index have their entry value.
            # A name that came later has only a current one.
            index = self.expr(place.args[1], {**env, **old}, None, logic=logic)
            value = self.access(place, view, [self.integer(index, place.args[1])], None, logic)
            for field in fields:
                value = self.field(value, field)
            return value

        if k in ("call", "implicit_call", "method") and path is not None:
            return self.call(node, env, path)
        if k in ("ok", "err") and path is not None:
            if (len(a) == 1 and k == "ok" and self.program.effect_modules and
                    self.program.results.get(node.ty, [None])[0] == "Unit"):
                return Outcome(self.ops.BoolVal(True), None, self.fresh(self.program.results[node.ty][1], node))
            if len(a) != 2 or node.ty not in self.program.results:
                self.unsupported(node, "a Result without a value payload")
            success, error = self.program.results[node.ty]
            payload = evaluate(a[1])
            if k == "ok":
                return Outcome(self.ops.BoolVal(True), payload, self.fresh(error, node))
            return Outcome(self.ops.BoolVal(False), self.fresh(success, node), payload)

        if k == "match":
            return self.match(node, env, path, old, logic=logic, expected=expected)
        if k == "negate":
            return self.ops.Not(self.boolean(evaluate(a[0]), a[0]))
        if k == "branch" and len(a) == 3:
            test = self.boolean(evaluate(a[0]), a[0])
            yes = evaluate(a[1], test, expected)
            guard = self.ops.Not(test) if path is not None or logic is not None else None
            no = evaluate(a[2], guard, expected)
            tagged = (isinstance(yes, (Option, Union, data_types.Product, static_calls.Reference))
                      and type(yes) is type(no) and yes.ty == no.ty)
            binary = isinstance(yes, Slice) and isinstance(no, Slice) and yes.element == no.element == "u8"
            if path is None and not (tagged or binary or
                                     self.ops.is_expr(yes) and self.ops.is_expr(no) and yes.sort() == no.sort()):
                self.reject(node, "contract_type", "expected matching scalar branch types")
            return merge(self.ops, test, yes, no)
        if k in ("both", "either"):
            left = self.boolean(evaluate(a[0]), a[0])
            guard = left
            if k == "either" and (path is not None or logic is not None):
                guard = self.ops.Not(left)
            right = self.boolean(evaluate(a[1], guard), a[1])
            return self.ops.And(left, right) if k == "both" else self.ops.Or(left, right)

        if k == "compare":
            a = self._comparison_order(a, env, path)
            left = evaluate(a[0])
            facts = []
            for before, op, term in zip(a[::2], a[1::2], a[2::2]):
                hint = left.ty if isinstance(left, (Option, Union, data_types.Product, static_calls.Reference)) else None
                right = evaluate(term, want=hint)
                facts.append(self._comparison(left, op, right, before, term, path))
                left = right
            return self.ops.And(*facts)

        if k in ("add", "sub", "binary"):
            op = a[1].text if k == "binary" else "+" if k == "add" else "-"
            if op == "==>" and path is None:
                test = self.boolean(evaluate(a[0]), a[0])
                return self.ops.Implies(test, self.boolean(evaluate(a[2], test), a[2]))
            policy = None
            if op in EXPLICIT:
                if path is None:
                    self.unsupported(node, "machine overflow policies in contracts")
                op, policy = op[0], op[1]
            left = self.integer(evaluate(a[0]), a[0])
            right = self.integer(evaluate(a[-1]), a[-1])
            if op not in ARITHMETIC:
                self.unsupported(node, f"operator {op}")
            value = (self.divide(node, op, left, right, path, logic) if op in ("/", "%")
                     else self.ops.arithmetic(op, left, right) if hasattr(self.ops, "arithmetic")
                     else ARITHMETIC[op](left, right))
            if policy is not None:
                value = self.explicit_integer(node, policy, value)
            elif path is not None:
                self.range_check(node, value, path)
                self.ranged.add(id(node))
            if path is not None and op == "-" and policy in (None, "%") and self.ops.is_int_value(right):
                return self.words.minus(left, right.as_long(), value, *self.program.bounds[node.ty])
            return value
        self.unsupported(node, k)

    def _operands(self, node, env, path, old, logic):
        """Evaluate children under their own guards and restore the parent's polarity."""
        k, a = node.kind, node.args

        def evaluate(part, when=None, want=None):
            def under(guard):
                return guard if guard is None or when is None else self.ops.And(guard, when)
            if path is not None and when is not None:
                # A match inside an expression can assign an outer local.
                # The right side of && or || and the two arms of if change
                # their caller's state only when that operand runs.
                local = env.copy()
                value = self.expr(part, local, under(path), old, under(logic), want)
                for key in env:
                    env[key] = merge(self.ops, when, local[key], env[key])
                return value
            before = self.polarity
            if before is not None:
                self.polarity = before*side(part)
            try:
                return self.expr(part, env, under(path), old, under(logic), want)
            finally:
                self.polarity = before

        def side(part):
            """Whether this part of a claim has to hold, has to fail or can do either."""
            if k in ("both", "either") or k == "branch" and part is not a[0]:
                return 1
            if k == "binary" and a[1].text == "==>":
                return -1 if part is a[0] else 1
            return -1 if k == "negate" else 0

        return evaluate

    def _check_type(self, node):
        if (node.ty and node.ty not in ("Bool", "Unit", "Bytes", "ByteVec", "ByteView")
                and node.ty not in storage.HANDLES
                and node.ty not in self.program.bounds and node.ty not in self.program.records
                and node.ty not in self.program.results and node.ty not in self.program.markers
                and node.ty not in self.program.options and node.ty not in self.program.unions
                and node.ty not in self.program.static.types
                and not (node.ty.startswith("0V") and (node.ty[2:] in SLICE_ELEMENTS or
                                                       node.ty[2:] in self.program.records or
                                                       node.ty[2:] in self.program.static.types))):
            self.unsupported(node, f"type {node.ty}")

    def _option_constructor(self, node, env, path, choice):
        """Return the specialization, payload type and tag of an Option constructor."""
        k, a = node.kind, node.args
        if (path is None and k == "call" and a[0].kind == "type_apply" and
                a[0].args[0].text in ("Some", "None") and self.program.visible_option[self.scope.file]):
            owner = self.program.visible_option[self.scope.file]
            explicit = self.constructor_type(owner, a[0], choice)
            if choice is not None and explicit != choice:
                self.reject(a[0], "contract_type", "expected the same Option specialization")
            choice = explicit
        if choice in self.program.options:
            owner, element = self.program.options[choice]
            prefix = owner.removesuffix("Option") if path is not None else ""
            label = a[0].text
            if path is None and a[0].kind == "type_apply":
                label = a[0].args[0].text
            if label in (prefix + "Some", prefix + "None") and label not in env:
                self.option_owner(choice, a[0])
                some = label == prefix + "Some"
                if len(a) != 1 + int(some):
                    self.reject(node, "contract_type", "expected None or Some(value)")
                return choice, element, some
        return None

    def _check_count_byte(self, node):
        if len(node.args) != 3:
            self.reject(node, "contract_type", "count_byte expects a byte string and a byte")
        # A checked equation can contain a count several calls away.
        if self.precondition is not None:
            self.unsupported(self.precondition, "count_byte in a precondition")
        if isinstance(self.fn, Record) or isinstance(self.scope, Record):
            self.unsupported(node, "count_byte in a record invariant")

    def _render_integer(self, node, value, logic):
        name = node.args[0].text
        byte = name == "byte"
        lo, hi = (0, 255) if byte else (-2**63, 2**64-1)
        if logic is not None:
            self.prove(self.ops.Implies(logic, self.ops.And(lo <= value, value <= hi)), node,
                       "contract_range", f"{name} argument may be outside {lo} through {hi}")
        render = output_logic.single if byte else output_logic.decimal
        return render(self.ops, self.literal(b""), value)

    def _bind_range(self, node, env, old, start, end):
        """Give the quantified index a fresh name and evaluate its claim at any index."""
        a = node.args
        if self.empty_range(a[1], a[2], start, end, env):
            self.reject(node, "empty_range", "this range is empty for every input, so the claim is always true. "
                        "Write the smaller bound first")
        binding, body = a[3].args
        if binding.text in env or binding.text == "out":
            self.reject(binding, "duplicate_binder", "a quantified index needs its own name")
        self.serial += 1

        def claim(i, guard=None):
            old_scope = {**old, binding.text: i} if old is not None else None
            self.words.depth += 1
            try:
                return self.boolean(self.expr(body, {**env, binding.text: i}, None, old_scope, guard), body)
            finally:
                self.words.depth -= 1

        return f"index{self.serial}", body, claim

    def _old_place(self, node, env, old):
        if old is None:
            self.reject(node, "old_outside_ensures", "old needs an ensures clause, loop invariant or proof statement")
        slot, fields = storage.indexed_field(node.args[1])
        place = slot or node.args[1]
        indexed = slot is not None
        base = place.args[0] if indexed else place
        root = base.text if base.kind == "NAME" else self.path(base)[0]
        if root in env and root not in old:
            self.reject(place, "unknown_name", f"{root} did not exist when the function began")
        return place, base, indexed, fields

    def _comparison_order(self, a, env, path):
        if path is None and len(a) == 3 and a[1].text in ("==", "!=") and a[0].kind in ("variable", "call"):
            head = a[0].args[0]
            name = head.args[0].text if head.kind == "type_apply" else head.text
            # A typed operand can select the other side's constructor or function.
            if head.kind == "NAME" and name not in env and (
                    a[0].text or name in ("None", "Some") or name in self.program.constructors[self.scope.file]
                    or name in self.program.types.visible[self.scope.file]):
                return a[::-1]
        return a

    def _comparison(self, left, op, right, before, term, path):
        """Check one link in a chain, with both operands already evaluated."""
        if path is None and isinstance(left, static_calls.Reference) and op.text in ("==", "!="):
            equal = self.payload_equal(left.ty, left, right, op)
            return equal if op.text == "==" else self.ops.Not(equal)
        if isinstance(left, data_types.Product) and op.text in ("==", "!="):
            if not isinstance(right, data_types.Product) or left.ty != right.ty:
                self.reject(op, "contract_type", "expected the same record specialization")
            equal = self.payload_equal(left.ty, left, right, op)
            if path is not None and self.program.quantified:
                equal = self.runtime_predicate(equal, op)
            return equal if op.text == "==" else self.ops.Not(equal)
        if (isinstance(left, Slice) and isinstance(right, Slice)
                and left.element == right.element == "u8" and op.text in ("==", "!=")):
            same = byte_logic.equal(self.ops, left, right)
            if path is not None:
                same = self.runtime_predicate(same, op)
            return same if op.text == "==" else self.ops.Not(same)
        if isinstance(left, (Union, Option)) and op.text in ("==", "!="):
            equal = (self.option_equal(left, right, op) if isinstance(left, Option)
                     else self.union_equal(left, right, op))
            if path is not None and self.program.quantified:
                equal = self.runtime_predicate(equal, op)
            return equal if op.text == "==" else self.ops.Not(equal)
        if (isinstance(left, Marker) and isinstance(right, Marker) and left == right
                and op.text in ("==", "!=")):
            return self.ops.BoolVal(op.text == "==")
        if not (self.ops.is_int(left) and self.ops.is_int(right) or
                op.text in ("==", "!=") and self.ops.is_bool(left) and self.ops.is_bool(right)):
            self.reject(op, "contract_type", "expected comparable scalar values")
        fact = self.words.compare(COMPARE[op.text], left, right)
        if op.text == "==" and path is None:
            self.tables.equate(before, term)
        return fact

    def empty_range(self, lo, hi, start, end, env):
        """Recognize bounds that leave no index for any input, even before solving."""
        if not literal(hi):
            return self.program.source(self.scope, lo) == self.program.source(self.scope, hi)
        if literal(lo):
            return end.as_long() <= start.as_long()
        # The parser also calls a signed record field named len a length.
        size = (lo.kind == "length" and isinstance(env.get(lo.args[0].text), Slice)
                or lo.kind == "project" and lo.args[0].kind == "slice" and lo.args[1].text == "len")
        return size and end.as_long() <= 0

    def explicit_integer(self, node, policy, value):
        left, _, right = node.args
        ty = left.ty
        if ty != right.ty or ty not in self.program.bounds:
            self.unsupported(node, f"explicit arithmetic on {ty}")
        lo, hi = self.program.bounds[ty]
        if policy == "?":
            payloads = self.program.results.get(node.ty)
            if not payloads or payloads[0] != ty or payloads[1] not in self.program.markers:
                self.unsupported(node, "fallible arithmetic without the matching Overflow marker")
            return Outcome(self.ops.And(lo <= value, value <= hi), value, Marker(payloads[1]))
        if node.ty != ty:
            self.unsupported(node, "inconsistent arithmetic width")
        if policy == "%":
            return lo + (value - lo) % (hi - lo + 1)
        return self.ops.If(value < lo, lo, self.ops.If(value > hi, hi, value))

    def divide(self, node, op, left, right, path, logic):
        denominator = node.args[-1]
        known = literal(denominator)
        floor = path is None and op in ("/", "%")
        if known:
            divisor = right.as_long()
            if not divisor:
                self.reject(denominator, "zero_divisor", "expected a nonzero divisor")
            if floor and divisor < 0:
                self.reject(denominator, "negative_divisor",
                            "logical / and % need a positive divisor. Use trunc_div or trunc_rem for either sign")
        else:
            divisor = right
            # Substitution reuses the declaration's definedness proof.
            # In bodies, a preceding ? or return may have left this path.
            guard = self.active(path) if path is not None else logic
            if guard is not None:
                self.prove(self.ops.Implies(guard, right != 0), denominator, "zero_divisor",
                           "the divisor can be zero", outcome={"divisor": right})
                if floor:
                    self.prove(self.ops.Implies(guard, right > 0), denominator, "negative_divisor",
                               "logical / and % need a positive divisor. Use trunc_div or trunc_rem for either sign",
                               outcome={"divisor": right})
        if floor or (path is not None and node.ty.startswith("u")):
            return ARITHMETIC[op](left, right)
        quotient, remainder = truncating_division(self.ops, left, divisor)
        if op in ("/", "trunc_div"):
            return quotient
        if path is not None and (not known or divisor == -1):
            # MIN % -1 traps even though its mathematical remainder is zero.
            lo, _ = self.program.bounds[node.ty]
            safe = self.ops.Or(left != lo, right != -1)
            self.prove(self.ops.Implies(self.active(path), safe), node, "out_of_range",
                       f"remainder needs a representable {node.ty} quotient", outcome={"quotient": quotient})
        return remainder

    def access(self, node, base, bounds, path, logic):
        if not isinstance(base, Slice):
            self.unsupported(node, "indexing a value other than a vector or slice")
        if node.kind == "slice":
            lo, hi = bounds
        else:
            i, = bounds
        # A substitution reuses the declaration's definedness proof. Only
        # construct the bounds question when we are going to ask it.
        if path is not None or logic is not None:
            length = base.length
            if node.kind == "slice":
                safe = self.ops.And(0 <= lo, lo <= hi, hi <= length)
                detail = {"lower": lo, "upper": hi, "length": length}
                message = "slice bounds may violate 0 <= lower <= upper <= length"
            else:
                safe = self.ops.And(0 <= i, i < length)
                detail = {"index": i, "length": length}
                message = "index may be outside the slice"
            if path is not None:
                self.prove(self.ops.Implies(self.active(path), safe), node, "out_of_bounds", message, outcome=detail)
            else:
                self.prove(self.ops.Implies(logic, safe), node, "contract_bounds",
                           f"contract is undefined because the {message}", outcome=detail)
        if node.kind == "slice":
            return Slice(base.element, base.data, base.start + lo, hi - lo, base.reads, labels=base.labels)
        # Each observed cell has the element type's range. Unobserved
        # cells can always be filled with zero. Never assume index safety.
        position = self.ops.arithmetic("+", base.start, i) if hasattr(self.ops, "arithmetic") else base.start + i
        base.reads.append(position)
        value = self.ops.read_cell(base.data, position) if hasattr(self.ops, "read_cell") else base.data[position]
        if not self.program.quantified and not base.labels:
            lo, hi = self.program.bounds[base.element]
            self.add(lo <= value, value <= hi)
        return base.decode(value)

    def bitwise(self, node, path, logic, evaluate):
        args = node.args
        op = "~" if node.kind == "complement" else args[1].text
        if node.ty not in self.program.bounds:
            # An operand with a mistake of its own, such as a misspelled name, has a clearer error.
            for part in args[::2]:
                self.integer(evaluate(part), part)
        ty = bit_logic.word_type(self, node)
        lo, hi = self.program.bounds[ty]
        width = (hi-lo).bit_length()

        def word(part):
            if path is not None and part.ty != ty:
                self.unsupported(part, "inconsistent bitwise operand type")
            value = self.integer(evaluate(part), part)
            if path is None and not bit_logic.operation(part):
                return bit_logic.operand(self, value, ty, part, logic)
            return value

        left = word(args[0])
        right = None
        if op in bit_logic.SHIFTS:
            count = args[-1]
            right = self.integer(evaluate(count), count)
            guard = self.active(path) if path is not None else logic
            if guard is not None:
                safe = self.ops.And(0 <= right, right < width)
                self.prove(self.ops.Implies(guard, safe), count, "shift_count",
                           f"shift count must be between 0 and {width-1} for {ty}",
                           outcome={"count": right, "width": self.ops.IntVal(width)})
        elif op != "~":
            right = word(args[-1])
        return self.words.combine(op, left, right, lo, hi)

    def range_check(self, node, value, path):
        if node.ty not in self.program.bounds:
            self.unsupported(node, f"arithmetic on {node.ty}")
        fits = self.words.fits(value, *self.program.bounds[node.ty])
        d = self.program.definitions.get(self.fn.symbol)
        self.prove(self.ops.Implies(self.active(path), fits), node, "out_of_range",
                   f"operation can leave the {node.ty} range" + (definitions.advice(self.program, d, node) if d else ""),
                   outcome={"value": value})

    def runtime_predicate(self, result, node):
        # A quantified condition may not reduce when evaluated directly in
        # a model. Give its machine Bool a concrete slot for diagnostics.
        if not self.ops.is_bool(result):
            return result
        value = self.fresh("Bool", node)
        self.add(value == result)
        return value


# Load the shared types after the class so either module can be imported first.
from . import (bit_logic, byte_logic, data_types, definitions, file_logic, output_logic, proof_calls, static_calls,
               storage, worker_logic)
from .contracts import (ARITHMETIC, COMPARE, EXPLICIT, Function, Marker, OPERATORS, Option, Outcome, Record,
                        SLICE_ELEMENTS, Slice, Union, literal, merge, truncating_division)
from .induction import PROOF_ONLY
