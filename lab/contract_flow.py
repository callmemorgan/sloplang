"""Track branches, returns, loop invariants and progress through a function body."""

from dataclasses import replace


class ControlFlow:
    def looks_known(self, name, payload, logical):
        """Tell whether a pattern seems to test its payload for a case, function or constant, but names the payload instead.

        A body can use the name of a function for another kind of value. A promise about Some(limit) must not be about any Some.
        """
        file = self.scope.file
        return (name in ("Ok", "Err") or name in self.program.constructors[file]
                or isinstance(payload, Union) and name in payload.slots
                or isinstance(payload, Option) and name in ("Some", "None")
                or logical and name == "usize_max"
                or (logical or isinstance(payload, static_calls.Reference)) and self.program.declares(file, name))

    def arms(self, node, value, env, path):
        """The condition, the body and the bindings of each arm, once they cover every case exactly once."""
        subject, *arms = node.args
        if path is not None and isinstance(value, data_types.Product):
            return [self.fields(arms, value, env)]
        prefix = ""
        if isinstance(value, Union):
            if value.ty not in self.program.visible_unions[self.scope.file]:
                self.reject(subject, "union_scope", "import the tagged union to match its variants")
            if path is not None:
                prefix = f"{self.program.union_decls[value.ty].file}_"
            cases = {label: (value.tag == i, data) for i, (label, data) in enumerate(value.slots.items())}
            issue = "union_pattern"
        elif isinstance(value, Option):
            self.option_owner(value.ty, subject)
            cases = {"Some": (value.present, value.payload), "None": (self.ops.Not(value.present), None)}
            issue = "option_pattern"
        elif isinstance(value, Outcome):
            cases = {"Ok": (value.ok, value.success), "Err": (self.ops.Not(value.ok), value.error)}
            issue = "result_pattern"
        else:
            self.reject(subject, "contract_type", "expected a tagged union, Result or Option")

        # Check the complete partition before using the last alternative as
        # the default. A shared arm contributes one body and one set of calls.
        pending = cases.copy()
        choices = []
        for arm in arms:
            pattern = arm.args[0]
            labels = pattern.args if pattern.kind == "alternatives" else (pattern,)
            tests = []
            payload = None
            for label in labels:
                name = label.text.removeprefix(prefix) if isinstance(value, Union) else arm.text
                if label.kind != "NAME" or not label.text.startswith(prefix) or name not in pending:
                    self.reject(label, issue, f"duplicate or unknown case {name}")
                test, payload = pending.pop(name)
                if len(labels) > 1 and payload is not None:
                    self.reject(label, issue, "shared cases cannot bind a payload")
                tests.append(test)
            # Ok(_) is another way to write Ok when its payload is Unit.
            skipped = (payload is None and isinstance(value, Outcome) and arm.text == "Ok"
                       and [n.text for n in arm.args[1:-1]] == ["_"])
            if not tests or len(arm.args) != (3 if payload is not None else 2) and not skipped:
                self.reject(arm, issue, "wrong number of pattern bindings")
            local = env.copy()
            if payload is not None:
                binding = arm.args[1]
                if binding.text in env or path is not None and binding.text in self.ghosts:
                    self.reject(binding, issue, "payload binding hides an existing name")
                if self.looks_known(binding.text, payload, path is None):
                    self.reject(binding, "payload_name", f"{binding.text} would accept any payload here. "
                                "Choose a new name and test it in the arm")
                local[binding.text] = payload
            choices.append((tests[0] if len(tests) == 1 else self.ops.Or(*tests), arm.args[-1], local))
        if pending:
            self.reject(node, issue, f"missing case {next(iter(pending))}")
        return choices

    def fields(self, arms, value, env):
        """Take a record apart. The one arm names each field in order, and _ drops one."""
        arm, *others = arms
        names = arm.args[1:-1]
        if others or len(names) != len(value):
            self.reject(arm, "record_pattern", "wrong number of pattern bindings")
        local = env.copy()
        for name, field in zip(names, value.values(), strict=True):
            if name.text != "_":
                if name.text in local or name.text in self.ghosts:
                    self.reject(name, "record_pattern", "payload binding hides an existing name")
                local[name.text] = field
        return self.ops.BoolVal(True), arm.args[-1], local

    def match(self, node, env, path, old=None, returns=True, logic=None, expected=None):
        value = self.expr(node.args[0], env, path, old, logic)
        branches = []
        for taken, body, local in self.arms(node, value, env, path):
            if path is None:
                result = self.expr(body, local, None, old, self.ops.And(logic, taken) if logic is not None else None,
                                   expected)
                first = branches[0][1] if branches else result
                scalars = self.ops.is_expr(result) and self.ops.is_expr(first) and result.sort() == first.sort()
                binary = (isinstance(result, Slice) and isinstance(first, Slice)
                          and result.element == first.element == "u8")
                nominal = (isinstance(result, (Union, Option, data_types.Product))
                           and type(result) is type(first) and first.ty == result.ty)
                if not (scalars or binary or nominal):
                    self.reject(node, "contract_type", "expected matching arm types")
            else:
                result = self.body(body, local, self.ops.And(path, taken), returns)
                if returns and result is None:
                    # A return or loop jump has no value in this arm. Its
                    # guard has already been removed from the continuation.
                    result = self.fresh(node.ty or self.fn.result, body)
            branches.append((taken, result, local))
        _, result, changes = branches.pop()
        for taken, item, local in reversed(branches):
            if returns:
                result = merge(self.ops, taken, item, result)
            if path is not None:
                for key in env:
                    changes[key] = merge(self.ops, taken, local[key], changes[key])
        if path is not None:
            for key in env:
                env[key] = changes[key]
        return result if returns else None

    def active(self, path):
        # An earlier evaluation, including a sibling operand, may have
        # returned an error. A path alone describes only enclosing branches.
        return path if self.ops.is_true(self.live) else self.ops.And(path, self.live)

    def outputs(self, env, value):
        changes = {key: env[key] for key, _, mode in self.fn.params if mode in WRITABLE}
        for stream in self.streams:
            changes[stream] = env[stream]
        if self.fn.result != "Unit":
            changes["out"] = self.default if value is None else value
        return changes

    def leave(self, taken, changes):
        self.returns.append((taken, changes))
        self.live = self.ops.And(self.live, self.ops.Not(taken))

    def propagate(self, node, value, path, env):
        source = self.program.results.get(node.args[0].ty)
        result = self.program.results.get(self.fn.result)
        if (not isinstance(value, Outcome) or not source or not result
                or source[0] != node.ty or source[1] != result[1]):
            self.unsupported(node, "incompatible Result propagation")
        # Guards are disjoint by construction. Retain the first payload
        # from an active failure, including when the two Ok types differ.
        failed = self.ops.And(self.active(path), self.ops.Not(value.ok))
        # An Err writes back everything changed up to this operand. Later
        # operands and the enclosing assignment run only on the Ok path.
        error = Outcome(self.ops.BoolVal(False), self.default.success, value.error)
        self.leave(failed, self.outputs(env, error))
        return value.success

    def changed_streams(self, part):
        if part.kind == "indirect_call":
            return {k for t in self.program.static.targets[part.text] for k in self.program.output.writes[t]}
        if part.kind in ("call", "implicit_call"):
            return self.program.output.changed(chunk_logic.visitor(part) or part.args[0].text)
        return ()

    def writes_self(self, part):
        return (part.kind == "implicit_call" and part.args[0].text in self.program.functions
                and self.program.functions[part.args[0].text].params[0][2] in WRITABLE)

    def lent_slices(self, body):
        """The places that this code only lends as slices. Their lengths stay the same."""
        for item in body:
            for part in preorder(item):
                target = part.kind == "call" and self.program.functions.get(part.args[0].text)
                for (_, _, mode), arg in zip(target.params, part.args[1:]) if target else ():
                    if mode == "exclusive_slice":
                        yield id(arg.args[0] if self.lends_range(arg, mode) else arg)

    def store_path(self, target):
        """A field of an indexed record changes the vector's contents but never its length."""
        slot, fields = storage.indexed_field(target)
        if slot is None:
            return self.path(target), None, ()
        base = slot.args[0]
        place = [base.text] if base.kind == "NAME" else self.path(base)
        return place, slot, fields

    def store(self, node, env, path):
        target, rhs = node.args
        place, slot, fields = self.store_path(target)
        if slot is None:
            update(env, place, self.expr(rhs, env, path))
            return
        view = self.place(env, place)
        if (not fields or not isinstance(view, Slice) or view.fixed
                or not isinstance(view.data, storage.Columns)):
            self.unsupported(target, "a field store outside a vector of plain records")
        # The native code takes a checked slot address before the RHS. An
        # early return from either expression therefore sees the old row.
        index = self.integer(self.expr(slot.args[1], env, path), slot.args[1])
        self.access(slot, view, [index], path, None)
        value = self.expr(rhs, env, path)
        if self.place(env, place) is not view:
            self.unsupported(target, "a change to a vector with a pending field store")
        data = storage.store_field(self.ops, view.data, view.start + index, fields, value)
        update(env, place, replace(view, data=data))

    def loop_head(self, body, env, first):
        # Native checking forbids shadowing. Preserve the frame, including
        # untouched siblings of a field which is written or lent via mut.
        modified = set()
        contents, whole = set(), set()
        lent = set(self.lent_slices(body))
        for item in body:
            for part in preorder(item):
                modified.update((key,) for key in self.changed_streams(part))
                if part.kind == "method" and storage.operation(part) != "view":
                    place = self.path(part.args[0])
                elif self.writes_self(part):
                    place = ["self"]
                elif part.kind == "assign":
                    place = [part.args[0].text]
                elif part.kind == "store":
                    place, slot, _ = self.store_path(part.args[0])
                    if slot is not None:
                        lent.add(id(part))
                elif part.kind == "borrow_mut":
                    place = self.path(part)
                else:
                    continue
                if place[0] in env:
                    modified.add(tuple(place))
                    (contents if id(part) in lent else whole).add(tuple(place))
        head = env.copy()
        for place in sorted(modified):
            if any(place[:i] in modified for i in range(1, len(place))):
                continue
            ty = self.locals.get(place[0])
            value = env[place[0]]
            if place[0] in self.streams:
                fresh = self.trace(body[0])
                update(head, place, fresh if first is None else merge(self.ops, first, value, fresh))
                continue
            for field in place[1:]:
                ty = self.program.records[ty][field]
                value = value[field]
            if not ty:
                self.unsupported(body[0], "mutation without a local type")
            if isinstance(value, Slice) and (value.fixed or place in contents-whole):
                # Every write in the loop keeps the length. The old value of
                # an element survives only if the invariant says so.
                fresh = self.rewritten(value, body[0])
                update(head, place, fresh if first is None else merge(self.ops, first, value, fresh))
                continue
            fresh = self.fresh(ty, body[0])
            update(head, place, fresh if first is None else merge(self.ops, first, value, fresh))
        return head, {p[0]: head[p[0]] for p in sorted(modified)}

    def check_rules(self, rules, env, guard, stage):
        for rule in rules:
            claim = self.claim(rule, env, self.initial, guard=guard)
            self.prove(self.ops.Implies(guard, claim), rule, "invariant_" + stage,
                       ("loop invariant may fail on entry" if stage == "entry" else
                        "an iteration may break the loop invariant"), goal=self.program.source(self.fn, rule),
                       outcome={k: v for k, v in env.items()
                                if k in self.locals and (not isinstance(v, Slice) or v.fixed)})
            self.tables.settle()

    def join_jumps(self, state, jumps):
        # Each jump freezes the state at that statement. Discard any locals
        # declared inside the body or a match arm.
        for guard, local in jumps:
            state = {key: merge(self.ops, guard, local[key], value) for key, value in state.items()}
        return state

    def loop(self, node, env, path):
        rules, measure, body = loop_parts(node)
        ranged = measure is None
        start = stop = index = None
        test_writes = False
        if ranged:
            name, lower, upper = node.args[:3]
            index = name.text
            if index in self.ghosts:
                self.reject(name, "ghost_shadow", "the loop index hides a proof binding")
            # The endpoints are evaluated once, in order, outside the loop.
            start = self.integer(self.expr(lower, env, path), lower)
            stop = self.integer(self.expr(upper, env, path), upper)
        else:
            # The test may call a mutating helper. The measure is read
            # once per successful test, after any writes by that test.
            for expression in (node.args[0], measure):
                for part in preorder(expression):
                    if part.kind == "borrow_mut" or self.writes_self(part):
                        if expression is measure:
                            self.unsupported(part, "a write in a loop measure")
                        test_writes = True
                    if part.kind in ("assign", "store", "try", "return", "loop", "range_loop", "break", "continue"):
                        self.unsupported(part, "control flow or a direct write in a loop header")
                    if part.kind == "method" and storage.operation(part) != "view":
                        self.unsupported(part, "a vector write in a loop header")
                    if chunk_logic.visitor(part):
                        self.unsupported(part, "a parallel fold in a loop header")
                    if self.changed_streams(part):
                        self.unsupported(part, "output in a loop header")
                    if expression is measure and (part.kind == "indirect_call" or (
                            part.kind in ("call", "implicit_call") and part.args[0].text in self.program.functions)):
                        self.unsupported(part, "a function call in a loop measure")

        entry = self.active(path)
        initial = env.copy()
        if ranged:
            initial[index] = start
        # Establish every invariant before introducing any assumption.
        self.check_rules(rules, initial, entry, "entry")
        if ranged:
            counter = self.fresh("usize", name)
            # Reversed and empty ranges execute zero iterations. Say nothing
            # about a path that skips the loop. Its endpoints may fit no
            # usize, and then this fact would rule out that whole path.
            for fact in (start <= counter, counter <= self.ops.If(start <= stop, stop, start)):
                self.add(fact if self.ops.is_true(entry) else self.ops.Implies(entry, fact))
        # The invariant describes the state *before* the test. Anything
        # the test can change must be arbitrary at an induction head too.
        repeated = (node.args[0], *body) if test_writes else body
        head, changed = self.loop_head(repeated, env, counter == start if ranged else None)
        if ranged:
            changed[index] = head[index] = counter
        self.heads.append((entry, node, changed))
        self.tables.heads = []
        for rule in rules:
            self.add(self.ops.Implies(entry, self.predicate(rule, head, self.initial)))
        self.tables.forward([counter] if ranged else [v for v in changed.values() if self.ops.is_int(v)])

        if ranged:
            test = counter < stop
        else:
            guard = node.args[0]
            test = self.boolean(self.expr(guard, head, entry), guard)
        taken = self.ops.And(entry, test)
        if not ranged:
            before = self.integer(self.expr(measure, head, taken), measure)
        self.jumps.append({"continue": [], "break": []})
        step = head.copy()
        self.statements(body, step, taken, False)
        jumps = self.jumps.pop()
        continued = jumps["continue"]
        step = self.join_jumps({key: step[key] for key in head}, continued)
        if continued:
            self.live = self.ops.Or(self.live, *(guard for guard, _ in continued))
        back = self.active(taken)
        if ranged:
            step[index] = counter + 1
            # The implicit increment is safe even when stop is usize.max.
            self.prove(self.ops.Implies(back, self.ops.And(counter < step[index], step[index] <= stop)),
                       node, "range_progress", "the induction variable must advance within the range")
        elif self.strong_progress:
            try:
                after = self.integer(self.expr(measure, step, back), measure)
                self.prove(self.ops.Implies(back, self.ops.And(0 <= after, after < before)), measure, "loop_decrease",
                           "the loop measure must decrease on every back edge",
                           goal=self.program.source(self.fn, measure), outcome={"before": before, "after": after})
            except (Rejected, Failure) as error:
                raise RetryProgress from error
        self.check_rules(rules, step, back, "step")
        if not ranged and (test_writes or not self.strong_progress):
            # The invariant holds before testing again, even on exit.
            # Compare only two consecutive entries to the body. Evaluate
            # the next test on a copy to preserve the induction head.
            following = step.copy()
            again = self.boolean(self.expr(guard, following, back), guard)
            continuing = self.ops.And(back, again)
            after = self.integer(self.expr(measure, following, continuing), measure)
            self.prove(self.ops.Implies(continuing, self.ops.And(0 <= after, after < before)),
                       measure, "loop_decrease", "the loop measure must decrease before the next iteration",
                       goal=self.program.source(self.fn, measure), outcome={"before": before, "after": after})

        # The induction step ends here. Only a false test or a break can
        # reach the next statement. Earlier returns have their own guards.
        breaks = jumps["break"]
        self.live = self.ops.Or(self.ops.And(self.live, self.ops.Not(back)), *(guard for guard, _ in breaks))
        env.update(self.join_jumps({key: head[key] for key in env}, breaks))

    def statements(self, items, env, path, returns):
        # A block and one symbolic iteration each own their proof names.
        # Back edges keep only the bindings visible at the loop header.
        outer = self.ghosts
        self.ghosts = outer.copy()
        try:
            for item in items[:-1] if returns else items:
                self.body(item, env, path, False)
            return self.body(items[-1], env, path, True) if returns else None
        finally:
            self.ghosts = outer

    def body(self, node, env, path, returns):
        if node.kind == "block":
            local = env.copy()
            result = self.statements(node.args, local, path, returns)
            for name in env:
                env[name] = local[name]
            return result
        if node.kind == "return":
            value = self.body(node.args[0], env, path, self.fn.result != "Unit")
            self.leave(self.active(path), self.outputs(env, value))
            return None
        if node.kind in ("break", "continue"):
            if not self.jumps:
                self.unsupported(node, "a jump outside a loop")
            taken = self.active(path)
            self.jumps[-1][node.kind].append((taken, env.copy()))
            self.live = self.ops.And(self.live, self.ops.Not(taken))
            return None
        if returns:
            return self.expr(node, env, path)
        if node.kind == "ghost":
            name, value = node.args
            if name.text == "self" or name.text in env or name.text in self.ghosts:
                self.reject(name, "ghost_shadow", "a proof binding needs its own local name")
            # Expressions are immutable snapshots. Updates to records
            # copy the affected fields and vector writes produce new arrays.
            self.ghosts[name.text] = self.expr(value, env | self.ghosts, None,
                                               self.initial, self.active(path))
        elif node.kind == "prove":
            # Discharge the claim before making it available. Both the
            # obligation and the new fact refer to this path and state.
            guard = self.active(path)
            if proof_calls.use_lemma(self, node, env, guard):
                return None
            claim = self.claim(node, env, self.initial, guard=guard)
            fact = self.ops.Implies(guard, claim)
            names = {term.text for term in preorder(node.args[0]) if term.kind == "NAME"}
            self.prove(fact, node, "assertion", "the claim may be false here",
                       goal=self.program.source(self.fn, node),
                       outcome={k: v for k, v in (env | self.ghosts).items() if k in names and
                                (k not in self.initial or k in self.locals)})
            if definitions.uses(self.program, node):
                self.tables.settle()
                fact = self.ops.Implies(guard, self.predicate(node, env, self.initial))
            self.add(fact)
        elif node.kind in ("loop", "range_loop"):
            if self.program.effect_modules and any(k in self.program.stateful or k in self.program.effect_users
                                                   for k in node.calls(self.program.static.targets)):
                from . import worker_logic
                return worker_logic.unroll(self, node, env, path)
            self.loop(node, env, path)
        elif node.kind == "match":
            self.match(node, env, path, returns=False)
        elif node.kind == "branch":
            test = self.boolean(self.expr(node.args[0], env, path), node.args[0])
            yes, no = env.copy(), env.copy()
            self.body(node.args[1], yes, self.ops.And(path, test), False)
            if len(node.args) == 3:
                self.body(node.args[2], no, self.ops.And(path, self.ops.Not(test)), False)
            for key in env:
                env[key] = merge(self.ops, test, yes[key], no[key])
        elif node.kind in ("bind", "typed_bind", "mutable", "typed_mutable", "assign"):
            if node.args[0].text in self.ghosts:
                self.reject(node.args[0], "ghost_shadow", "a local cannot hide a proof binding")
            env[node.args[0].text] = self.expr(node.args[-1], env, path)
            if node.kind in ("mutable", "typed_mutable"):
                self.locals[node.args[0].text] = node.ty
        elif node.kind == "store":
            self.store(node, env, path)
        elif node.kind == "indirect_call":
            static_calls.invoke(self, node, env, path, merge)
        elif node.kind in ("call", "implicit_call", "method"):
            self.call(node, env, path)
        elif node.kind != "unit":
            self.unsupported(node, node.kind)


# Load the shared types after the class so either module can be imported first.
from . import chunk_logic, data_types, definitions, proof_calls, static_calls, storage
from .contracts import (Option, Outcome, Rejected, RetryProgress, Slice, Union, WRITABLE, merge, update)
from .focus_proof import Failure
from .induction import loop_parts, preorder
