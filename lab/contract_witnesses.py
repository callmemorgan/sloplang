"""Explain failures and check counterexamples before reporting them."""


class Diagnostics:
    def reject(self, node, code, message, **extra):
        if code == "out_of_range" and (hint := self.parameter_bound(node)):
            extra["help"] = f"If all callers meet this bound, add requires {hint} to {self.fn.name}."
        self.program.reject(self.fn, node, code, message, **extra)

    def parameter_bound(self, node):
        """A bound on an unsigned helper's own inputs that would make this operation safe."""
        f = self.fn
        if (f.public or f.symbol == "main" or f.pre or f.post or f.template or f.symbol.startswith("0L")
                or node.kind not in ("add", "sub") or not node.ty.startswith("u")):
            return None
        names = {name for name, ty, mode in f.params if ty == node.ty and mode == "values"}
        left, right = node.args
        if left.kind != "variable" or left.args[0].text not in names:
            return None
        a = left.args[0].text
        if right.kind == "variable" and right.args[0].text in names:
            b = right.args[0].text
        elif right.kind == "number":
            b = right.args[0].text
        else:
            return None
        return f"{b}<={a}" if node.kind == "sub" else f"{a}<={node.ty}.max-{b}"

    def unsupported(self, node, feature):
        self.reject(node, "unsupported_proof", f"cannot prove {feature} in this profile")

    def undecided(self, site, reason, about, asked):
        """Say that the solver gave up and what to try. Nobody knows yet if the program is right."""
        limit = {"steps": "ran out of steps", "memory": "ran out of memory",
                 "function": "used up all its steps for this function"}.get(reason)
        if asked and asked["obligation"] == "storage_limit":
            why = f"The solver {limit}" if limit else f"The solver could not prove the allocation fits because {reason}"
            self.reject(site, "unknown", f"{about}. {why}", detail=reason, **asked,
                        help="Limit the length of the input with requires or the length of the vector with an invariant.")
        if not limit:
            self.reject(site, "unknown", f"solver could not decide this obligation because {reason}",
                        detail=reason, **(asked or {}))
        advice = {}
        if about in ("find an input that meets the requires clauses", "find a result that this contract rules out"):
            advice["help"] = "Slop hasn't checked the body yet. Try a simpler contract or add a lemma."
        if asked:
            rule = "put the rule behind this claim in a lemma and apply it here with prove."
            if reason == "function":
                tip = "Move part of this function into a helper with its own contract."
            elif self.heads:
                tip = "Add an invariant with what this claim needs from the loop, or " + rule
            else:
                tip = rule.capitalize()
            advice = {**asked, "help": f"Your code may still be right. {tip}"}
        self.reject(site, "unknown", f"solver could not decide this obligation. It {limit} before it could {about}",
                    detail=reason, **advice)

    def slice_witness(self, model, violation, node):
        inputs = [v for v in self.initial.values() if isinstance(v, Slice)]
        if not inputs:
            return model
        # A satisfying assignment can have an enormous length. Prefer a
        # short example without restricting the original proof or losing
        # the first witness when an optional follow-up is inconclusive.
        lengths = (0, 1, 2, 4, 8)
        for limit in lengths:
            if all(values(model, x.length) <= limit for x in inputs):
                break
            short = self.ops.And(*(x.length <= limit for x in inputs))
            smaller = self.model(violation, None, *self.tables.local, short, diagnostic=True)
            if smaller is not None:
                model = smaller
                break
        else:
            # An incremental solver can leave a short input undecided even
            # after finding a violation on a slice far too long to replay.
            # Pin lengths and try zero offsets before solving from scratch.
            # Only a witness for the original violation can replace it.
            if (self.program.quantified and isinstance(self.fn, Function) and
                    any(values(model, x.length) > 128 for x in inputs)):
                fixed = [x.length == lengths[-1] for x in inputs]
                fixed.extend(self.initial[k] == 0 for k, ty, mode in self.fn.params
                             if ty == "usize" and mode == "values")
                facts = (*self.facts, violation, *self.tables.local, *fixed)
                probe = self.ops.SolverFor(self.program.logic, ctx=self.context)
                probe.set(rlimit=10*contracts.OPTIONS["rlimit"], random_seed=0)
                probe.add(*self.terms(facts))
                if self.check(probe) == self.ops.sat:
                    found = probe.model().translate(violation.ctx)
                    if self.products is None or self.products.confirm(found, facts):
                        model = found
        # Prefer small cell values too, while keeping any short lengths.
        if any(x.reads for x in inputs):
            sizes = [x.length == values(model, x.length) for x in inputs]
            bits = [self.ops.And(-1 <= a[i], a[i] <= 1) for x in inputs
                    for a in (x.data.leaves() if isinstance(x.data, storage.Columns) else (x.data,)) for i in x.reads]
            smaller = self.model(violation, None, *self.tables.local, *sizes, *bits, diagnostic=True)
            if smaller is not None:
                model = smaller
        if self.program.quantified:
            # Whole-range predicates also observe indices not explicitly
            # selected in the tree. Keep the solver's complete model.
            return model
        # Materialize all inputs before replacing any array. A read on
        # one slice may select the index to observe on a different slice.
        arrays = [(x.data, x.concrete(model)) for x in inputs]
        for data, cells in arrays:
            model.update_value(data, cells)
        if not self.ops.is_true(model.eval(violation, model_completion=True)):
            self.reject(node, "unknown", "could not reconstruct a slice witness")
        return model

    def confirmed(self, model, violation, node, code, message, extra, outcome):
        """A failing case in which every recursive function has its real value."""
        from . import outcomes

        lists = [v.length for v in self.initial.values() if isinstance(v, Slice)] if self.tables.arrays else ()
        for most in (8, definitions.WIDE):
            if any(values(model, size) > most for size in lists):
                model = self.another(violation, [size <= most for size in lists]) or model
        known = [size <= definitions.WIDE for size in lists]
        first = detail = None
        for _ in range(contracts.CORRECTIONS):
            try:
                wrong = definitions.mistakes(self, model)
                if not wrong and not definitions.forbidden(self, model):
                    if code == "postcondition" and definitions.permits(self, model, node, outcome):
                        detail = "the proposed example satisfies this postcondition when the recursive calls run"
                        break
                    return model
                if wrong and first is None:
                    first = wrong[0]
                same = [fact for name, term in self.initial.items()
                        for fact in outcomes.fixed(self.ops, term, values(model, term))]
                if wrong:
                    # The same inputs can still break the claim. If not, try others.
                    known += [fact for mistake in wrong for fact in definitions.corrected(self, *mistake)]
                    model = self.another(violation, [*known, *same]) or self.another(violation, known)
                else:
                    known.append(self.ops.Not(self.ops.And(*same)))
                    model = self.another(violation, known)
                if model is None:
                    break
            except (Rejected, ValueError):
                if first is None:
                    detail = "Slop could not finish evaluating a recursive call for this example"
                break
        if detail:
            extra["detail"] = detail
            self.reject(node, code, message, **extra)
        self.reject(node, code, definitions.unconfirmed(*first) if first else definitions.UNCONFIRMED+
                    "Every one that Slop tried breaks a requires clause. A fact about a function in that clause is missing", **extra)

    def another(self, violation, known):
        """An example for a message. It never decides anything."""
        if not self.program.replaying:
            return self.model(violation, None, *self.tables.local, *known, diagnostic=True)
        from . import certificates, local_witness
        question = (*self.facts, violation, *self.tables.local, *known)
        kind, found = certificates.answer(question, 3*certificates.OPTIONAL_WORK, replaying=True)
        return local_witness.assignment(question, found) if kind == "witness" else None

    def counterexample(self, model, condition, args, outcome):
        model, extra = self.words.reading(model, complete=True), {}
        if args is not None:
            extra["arguments"] = values(model, args)
        if outcome is not None:
            extra["outcome"] = values(model, outcome)
        # A callee's contract can allow more than its particular body does.
        # Never present arbitrary allowed outputs as observed executions.
        active = [call.target for call in self.calls if values(model, call.guard)]
        heads = [{"start": loop.start, "values": values(model, state)}
                 for guard, loop, state in self.heads if values(model, guard)]
        if active:
            extra["contract_calls"] = [target.name for target in active]
            missing = [target.name for target in active if not target.public and not target.post
                       and target.symbol not in self.program.definitions]
            if missing:
                extra["missing_contracts"] = list(dict.fromkeys(missing))
        summaries = [name for path, name in self.reductions if values(model, path)]
        losses = [{"worker": name, "unconfirmed_from": values(model, start)}
                  for path, name, start in self.losses if values(model, path)]
        witness = "input"
        if self.windows:
            _, worker, lo, hi = self.windows[-1]
            extra["chunk"] = {"worker": worker, "start": values(model, lo), "end": values(model, hi)}
            witness = "chunk"
        elif heads:
            extra["loop_heads"] = heads
            witness = "induction"
        elif losses:
            extra["worker_losses"] = losses
            witness = "supervision"
        elif summaries:
            extra["bounded_workers"] = summaries
            witness = "reduction"
        elif self.counts.used and not self.program.replaying:
            # Local witnesses already checked all prefix counts exactly.
            witness = "count"
        elif active:
            extra["replay"] = Replay(self.program, model, self.words).explain(self.initial, self.calls, condition)
            witness = "contract"
        return dict(inputs=values(model, self.initial), witness=witness, **extra)


# Load the shared types after the class so either module can be imported first.
if __package__:
    from . import contracts, definitions, storage
    from .contracts import Function, Rejected, Replay, Slice, values
else:
    import contracts
    import definitions
    import storage
    from contracts import Function, Rejected, Replay, Slice, values
