"""Submit proof obligations, retry open questions and record the evidence."""


class ProofQueries:
    def terms(self, facts):
        if self.products is not None:
            facts = self.products.hide(*facts)
        # Reduce reads through concatenation and decimal formatting before
        # the array solver sees them. This is an exact rewrite, including
        # under a quantifier over a symbolic output position.
        if self.program.output.expand:
            facts = [self.ops.simplify(f, blast_select_store=True, expand_select_ite=True) for f in facts]
        return facts if self.context is None else [t.translate(self.context) for t in facts]

    def add(self, *facts):
        # A checked local retry needs the original terms, before hiding products.
        self.facts.extend(facts)
        if self.solver is not None:
            self.solver.add(*self.terms(facts))

    def certify(self, step, site, *rest, **options):
        """Take one step of a certificate. A question that stays open names its place in the source."""
        from .certificates import Failure
        try:
            return step(self.fn, site, *rest, **options)
        except Failure as exc:
            if exc.fields["code"] == "certificate_open":
                # Feasibility is asked at the declaration. Point to its
                # precondition without quoting the entire function body.
                site = site or self.fn.node.args[0]
                if site.kind == "function":
                    site = self.fn.pre[0] if self.fn.pre else site.args[0]
                exc.fields.update(self.program.place(self.fn, site), goal=self.program.source(self.fn, site))
            raise

    def check(self, solver, *terms):
        """Running out of memory leaves a question open, just like running out of steps."""
        try:
            return solver.check(*terms)
        except self.ops.Z3Exception as exc:
            if "out of memory" not in str(exc):
                raise
            return self.ops.unknown

    def model(self, test, site, *assumptions, diagnostic=False, defer_failure=False, split_returns=False,
              about="settle this question", asked=None, existence_only=False):
        # A smaller counterexample after an established failure is only
        # for display. Do not spend proof resources on optional queries.
        evidence = None if diagnostic else self.program.evidence
        if evidence is not None:
            question = (*self.facts, test, *assumptions)
            if evidence.uses_kernel:
                return self.certify(evidence.decide, site, question)
        terms = self.terms((test, *assumptions))
        solver = self.solver
        # A caller asking only about existence needs no model unless a
        # certificate or an abstract count or product needs checking too.
        enough = existence_only and evidence is None and not self.counts.used and self.products is None
        if enough and site is not None and self.program.quantified:
            # A short input is a witness to the full question. The bounds
            # are assumptions for just this check. Any other answer means
            # we must still ask about inputs of every length.
            short = [v.length <= 2 for v in self.initial.values() if isinstance(v, Slice)]
            if short and self.check(solver, *terms, *self.terms(short)) == self.ops.sat:
                return True
        result = self.check(solver, *terms)
        if result == self.ops.unknown and self.program.quantified and self.program.writable_slices:
            from . import instances
            if evidence is not None:
                evidence.probe()
            if instances.impossible(self.ops, [*self.solver.assertions(), *terms[1:]], terms[0], contracts.OPTIONS["rlimit"]):
                result = self.ops.unsat
            slices = [v for v in self.initial.values() if isinstance(v, Slice)]
            if result == self.ops.unknown and slices and not defer_failure and not self.counts.used:
                # Such a question asks for an example. Look at slices of at
                # most one element before anything longer.
                probe = self.ops.Then("simplify", "propagate-values", "solve-eqs", "simplify", "smt",
                                      ctx=self.context).solver()
                probe.set(random_seed=0, rlimit=4*contracts.OPTIONS["rlimit"])
                probe.add(*self.solver.assertions(), *terms, *self.terms([v.length <= 1 for v in slices]))
                if evidence is not None:
                    evidence.probe()
                if self.check(probe) == self.ops.sat:
                    result, solver = self.ops.sat, probe
        expanded = (self.words.used or self.substituted) and self.program.logic in (contracts.LOGIC, "QF_NIA")
        dispatch = self.program.storage and self.program.storage.get("function_elements")
        if result == self.ops.unknown and (expanded or dispatch):
            # Simplify quantified table updates or substitute equalities
            # before splitting words. Keep the original facts and guards.
            # A second unknown still cannot discharge an obligation.
            passes = ("qe-light",) if dispatch else ("propagate-values", "solve-eqs", "simplify")
            solver = self.ops.Then("simplify", *passes, "smt", ctx=self.context).solver()
            solver.set(rlimit=contracts.OPTIONS["rlimit"])
            solver.add(*self.solver.assertions(), *terms)
            if evidence is not None:
                evidence.probe()
            result = self.check(solver)
        if result == self.ops.unknown and self.program.second_look:
            # The answers to earlier questions can lead this one astray. Ask
            # a new solver, which sees the same facts and nothing else.
            solver = self.ops.SolverFor(self.program.logic, ctx=self.context)
            solver.set(**contracts.OPTIONS)
            solver.add(*self.solver.assertions(), *terms)
            if evidence is not None:
                evidence.probe()
            result = self.check(solver)
        # A merged return can put a large choice inside a quantified
        # read. Retry the full question under each of a few path guards.
        # Their complement covers the fallthrough and any other returns,
        # even if the guards overlap or do not describe all paths.
        if result == self.ops.unknown and split_returns and self.program.quantified and self.returns:
            guards = [taken for taken, _ in self.returns[:8]]
            guards.append(self.ops.Not(self.ops.Or(*guards)))
            solver = self.solver
            for guard in self.terms(guards):
                if evidence is not None:
                    evidence.case_probe()
                result = self.check(solver, *terms, guard)
                if result != self.ops.unsat:
                    break
        model = solver.model() if result == self.ops.sat else None
        if result == self.ops.unknown and (self.words.used or self.substituted):
            model = bit_logic.small_witness(self.ops, self.solver, terms)
        if result == self.ops.unknown and self.program.quantified and self.heads and defer_failure:
            # Small lengths cannot expose index-sum overflow. Try uniform
            # bytes at any length, retaining the entire original question.
            # Assert the equalities up front so Z3 can substitute them
            # before instantiating quantifiers. Only a witness is useful.
            arrays = [v.data for v in self.initial.values() if isinstance(v, Slice) and v.element == "u8"]
            if arrays and not self.counts.used:
                zeros = self.ops.K(self.ops.IntSort(), self.ops.IntVal(0))
                probe = self.ops.SolverFor(self.program.logic, ctx=self.context)
                probe.set(**contracts.OPTIONS)
                probe.add(*self.solver.assertions(), *terms, *self.terms([a == zeros for a in arrays]))
                if evidence is not None:
                    evidence.probe()
                if self.check(probe) == self.ops.sat:
                    model = probe.model()
        reason = None
        if result == self.ops.unknown and model is None and (site is not None or evidence is not None):
            if defer_failure or not self.counts.used:
                example = self.small_case(test, assumptions, evidence)
                if example is not None:
                    if evidence is not None and not defer_failure:
                        if not self.certify(evidence.record, site, question, example):
                            return None
                    return example
            result, model, reason = self.ask_again(terms, evidence)
            if result != self.ops.unknown:
                self.program.retry_routes.add("z3")
            elif not diagnostic and not self.counts.used:
                from . import certificates, second_tries
                work = self.program.second_look
                if not work and self.fn.symbol not in self.program.local_retries and second_tries.WAYS:
                    self.program.local_retries.add(self.fn.symbol)
                    work = second_tries.LOCAL_WORK
                if work:
                    question = (*self.facts, test, *assumptions)
                    kind, found = certificates.answer(question, work)
                    if kind == "refutation":
                        self.program.retry_routes.add("local_ranges")
                        result = self.ops.unsat
                    elif kind == "witness" and existence_only and (evidence is None or evidence.ranges):
                        # A range witness establishes existence. Scalar and
                        # lowered slice certificates need a model to fill in
                        # their variables, just like the exit status checker.
                        if evidence is not None:
                            self.certify(evidence.record, site, question, found)
                        self.program.retry_routes.add("local_ranges")
                        return True
        if model is not None:
            if enough:
                # Copying even an unread model into the shared context moves
                # Z3's fresh-name counter for unrelated functions.
                return True
            if self.context is not None:
                model = model.translate(test.ctx)
            if self.products is not None and not self.products.confirm(model, (*self.facts, test, *assumptions)):
                model, result, reason = None, self.ops.unknown, "it depends on a product of too many unknowns"
        if model is not None:
            if evidence is not None and not defer_failure:
                if not self.certify(evidence.record, site, question, model):
                    # A checked refutation can rule out an abstract count.
                    return None
            elif not diagnostic and self.counts.used:
                # An abstract count cannot establish nonvacuity. A checked
                # refutation can also rule out a spurious counterexample.
                try:
                    possible = tally.possible((*self.facts, test, *assumptions), model)
                except ValueError as exc:
                    if defer_failure:
                        return model  # Still reject the unproved obligation.
                    if site is None:
                        return None  # An optional coverage probe can fail.
                    self.reject(site, "unknown", "could not validate a byte count witness", detail=str(exc))
                if not possible:
                    if evidence is not None:
                        self.certify(evidence.record, site, question, None)
                    return None
            return model
        if result == self.ops.unsat:
            if evidence is not None:
                self.certify(evidence.record, site, question, None)
            return None
        if site is not None or evidence is not None:
            self.undecided(site or self.fn.node, reason or "steps", about, asked)
        return None

    def small_case(self, test, assumptions, evidence):
        """Look for a counterexample with small numbers. An empty search proves nothing."""
        # Finding one can be expensive with an arbitrary loop head or
        # several related byte counts. A bounded one refutes the full claim.
        if not self.program.quantified:
            return None
        states = (self.initial, self.heads[-1][2]) if self.heads else (self.initial,)
        small = [v.length if isinstance(v, Slice) else v
                 for state in states
                 for v in state.values() if isinstance(v, Slice) or self.ops.is_int(v)]
        if not small:
            return None
        if evidence is not None:
            evidence.probe()
        bounds = self.ops.And(*(self.ops.And(-4 <= x, x <= 4) for x in small))
        return self.model(test, None, *assumptions, bounds, diagnostic=True)

    def ask_again(self, terms, evidence):
        """Spend more steps, in other ways, on a question that the first try left open."""
        from . import second_tries
        limit = contracts.OPTIONS["rlimit"]
        used = self.program.retry_steps.get(self.fn.symbol, 0)
        result, model, steps, reason = second_tries.ask(
            [*self.solver.assertions(), *terms], self.program.logic, limit,
            second_tries.FUNCTION*limit-used, evidence.probe if evidence is not None else None)
        self.program.retry_steps[self.fn.symbol] = used+steps
        return result, None if model is None else model.translate(self.solver.ctx), reason

    def settles(self, kind, test, site, *more):
        """Whether this question surely has a witness or a refutation. An open one leaves no trace."""
        facts = (*self.tables.local, *more)

        def ask():
            return self.model(test, site, *facts, existence_only=True) is not None

        evidence = self.program.evidence
        try:
            if evidence is not None:
                return evidence.optional(self.fn, site, (*self.facts, test, *facts), kind, ask)
            return ask() == (kind == "witness")
        except Rejected:
            return False

    def prove(self, condition, node, code, message, *, args=None, outcome=None, **extra):
        self.obligations += 1
        violation = self.ops.Not(condition)
        if self.in_parts(condition, node):
            return
        broad = [fact for fact, _ in self.tables.broad]
        if broad and self.settles("refutation", violation, node, *broad):
            return
        asked = {"obligation": code, **{k: extra[k] for k in ("goal", "callee", "contract_file", "record") if k in extra}}
        model = self.model(violation, node, *self.tables.local, defer_failure=True, split_returns=(code == "postcondition"),
                           about=message if code == "storage_limit" else f"rule out this problem ({message})", asked=asked)
        if model is None:
            return
        if self.program.replaying:
            # The kernel has already established a violation. Display
            # the checked assignment on fresh searches only. A saved
            # certificate must never trigger search during replay.
            evidence = self.program.evidence
            if evidence is not None and not evidence.replaying:
                from . import local_witness
                try:
                    row = evidence.questions[-1]
                    model = local_witness.assignment((*self.facts, violation, *self.tables.local), row["witness"])
                    model = self.confirmed(model, violation, node, code, message, extra, outcome)
                    extra.update(self.counterexample(model, condition, args, outcome))
                except (ValueError, RecursionError, KeyError, TypeError, IndexError, AttributeError):
                    # A display limit cannot replace or reverse the source error.
                    pass
            self.reject(node, code, message, **extra)
        if self.heads:
            # Try a readable counterexample after failure. Inconclusive
            # shrinking never changes the verdict or discards a witness.
            operands = [v for state in (self.initial, self.heads[-1][2])
                        for v in state.values() if self.ops.is_int(v)]
            if operands:
                for cap in (1, 3, 8, 16, 255):
                    small = self.model(violation, None, *self.tables.local, self.ops.And(
                        *[self.ops.And(-cap <= term, term <= cap) for term in operands]), diagnostic=True)
                    if small is not None:
                        model = small
                        break
        model = self.confirmed(self.slice_witness(model, violation, node), violation, node, code, message, extra, outcome)
        if self.program.evidence is not None:
            # Only this path rejects a satisfying assignment. Try recording
            # the small example, but always report the original violation.
            self.certify(self.program.evidence.record, node, (*self.facts, violation, *self.tables.local), model, failure=True)
        try:
            extra.update(self.counterexample(model, condition, args, outcome))
        except ValueError as exc:
            extra["detail"] = str(exc)  # The claim is still false, even if this case is too large to show.
        self.reject(node, code, message, **extra)

    def in_parts(self, condition, node):
        """Try all parts of a claim. If any fails, ask the whole question instead."""
        evidence = self.program.evidence
        if evidence is None or self.counts.used:
            return False
        from . import instances, range_split
        from .focus_proof import Failure
        if self.program.writable_slices:
            questions = range_split.questions(self.ops, self.facts, condition)
        elif self.program.quantified and self.program.logic.endswith("NIA"):
            questions = range_split.product_cases(self.ops, self.facts, condition)
        elif self.program.quantified:
            questions = range_split.together(self.ops, self.facts, condition)
        else:
            return False
        if not questions or not evidence.expects(self.fn, node, questions[0]):
            return False
        before = evidence.mark_split()
        failed = False
        try:
            for question in questions:
                if evidence.uses_kernel:
                    failed = self.certify(evidence.decide, node, question) is not None
                elif not self.certify(evidence.refute, node, question):
                    *facts, goal = self.terms(question)
                    evidence.probe()
                    failed = not instances.impossible(self.ops, facts, goal, contracts.OPTIONS["rlimit"])
                    if not failed:
                        self.certify(evidence.record, node, question, None)
                if failed:
                    break
            else:
                return True
        except (Failure, Rejected):
            if evidence.replaying:
                raise
        evidence.rewind_split(before)
        return False


# Load the shared types after the class so either module can be imported first.
from . import bit_logic, contracts, tally
from .contracts import Rejected, Slice
