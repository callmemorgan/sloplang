"""Ordered std.workers chunk folds over a fresh team and a named pure handler."""

from dataclasses import dataclass, replace
from hashlib import sha256

from . import effect_logic, prove_receipts, prove_workers
from .data_types import Product
from .focus_proof import Failure
from .induction import loop_parts, preorder
from .versions import walk


NAME = "workers"
OPERATIONS = effect_logic.OPERATIONS[NAME]
PREDICATES = {"job_number", "job_size", "job_tag", "job_value"}
HELPERS = "e0057806994f44023c53576b3aa502b1b0d7e34a95344417e611a54621ec1912"


def source_digest():
    prove_workers.check_limit()
    return sha256("".join((prove_workers.ROOT / "bootstrap" / name).read_text()
                          for name in ("workers.h", "descriptors.h")).encode()).hexdigest()


def assumptions(used=()):
    yield ("Assumes a serial dispatcher, isolated child processes, exclusive batch tickets, and shared "
           "mappings that give each handler its immutable rows.")
    yield ("Assumes ordered, intact messages on each private IPC socket. A child publishes once and then "
           "acknowledges. A missing acknowledgement or Failed reply cannot complete the fold.")
    yield ("The proof covers returning executions only. Scheduling, signal delivery, process termination, and "
           "eventual replies are outside this guarantee.")


def verify(program):
    if source_digest() != HELPERS:
        raise ValueError("review changed worker helpers and their model")
    prefix = str(program.effect_modules[NAME])+"_"
    sites = [(program.functions[s], n, program.operations[n.args[0].text])
             for s, calls in program.effect_calls.items() for n in calls if n.args[0].text.startswith(prefix)]
    starts = [(f, n) for f, n, op in sites if op == "start"]
    dispatch = {f.symbol for f, _, op in sites if op in ("reserve", "push", "send", "wait", "wait_for")}
    if len(starts) != 1 or starts[0][0].symbol != "main" or len(dispatch) != 1:
        raise Failure("worker_fold", "start one team in main and borrow it in one chunk fold")
    caller, start = starts[0]
    handler = start.args[-1]
    worker = program.functions.get(handler.args[0].text) if handler.kind == "variable" else None
    if (not worker or worker.effects or not worker.post or worker.result != prefix+"Answer"
            or len(worker.params) != 1 or worker.params[0][1:] != (prefix+"Job", "values")):
        program.reject(caller, start, "worker_contract", "use a named pure Job handler with an Answer contract")
    fold = program.functions[next(iter(dispatch))]
    teams = [p for p in fold.params if p[1] == prefix+"Team"]
    callers = [s for s, calls in program.runtime_calls.items() for callee in calls if callee == fold.symbol]
    if (len(teams) != 1 or teams[0][2] != "shared" or callers != ["main"] or not fold.post
            or program.results.get(fold.result, [None])[0] != "usize" or caller.result != "usize"):
        program.reject(fold, fold.node, "worker_fold",
                       "call the fold once from main, borrow one Team and return a Result with a usize total")
    for fn, site, op in sites:
        if op == "stop" and fn is not caller:
            program.reject(fn, site, "worker_fold", "stop the team in main after the fold")
        if op in ("reserve", "wait", "wait_for") and (site.args[1].kind != "variable" or
                                                      site.args[1].args[0].text != teams[0][0]):
            program.reject(fn, site, "worker_fold", "use the same borrowed team throughout the fold")
    program.worker_fold = fold
    program.worker_handler = worker
    # Use one proof strategy for both halves of a split fold, including
    # when one of the bounds happens to be a small literal.
    program.worker_induction = any(n.kind == "range_loop" and fixed_range(n) is None and
                                   any(k in program.stateful for k in n.calls()) for n in preorder(fold.body))
    # The handler contract may be used only after its own obligations. A
    # callback cannot depend on the fold which uses it as an induction fact.
    if worker.symbol not in program.runtime_calls[fold.symbol]:
        program.runtime_calls[fold.symbol] += (worker.symbol,)
    program.worker_rows = any(n[0] == "call" and n[5][4] in (prefix+"item", "job_tag", "job_value")
                              for item in program.data["definitions"] for n in walk(item["node"]))
    protocol, _ = prove_receipts.sources()
    guards = prove_workers.extract(protocol, runtime_only=True)
    goals = prove_workers.check_width(guards, program.data["usize_bits"], program.evidence)
    return {"runtime_helpers_sha256": HELPERS, "protocol_checks": len(goals),
            **({"induction": "receipt_prefix"} if program.worker_induction else {}),
            "handler": worker.name, "fold": fold.name, "success": "all_confirmed_once"}


def fixed_range(node):
    # Keep the small, concrete proof for heterogeneous jobs, which may
    # have no single invariant describing their sizes or row contents.
    if not loop_parts(node)[0] and all(n.kind == "number" for n in node.args[1:3]):
        lo, hi = (int(n.args[0].text) for n in node.args[1:3])
        if 1 <= hi-lo <= 8:
            return range(lo, hi)


def unroll(check, node, env, path):
    """Check a range of worker operations, concretely or by induction."""
    rules, measure, body = loop_parts(node)
    if (measure or node.kind != "range_loop"
            or any(n.kind in ("break", "continue", "loop", "range_loop") for n in preorder(node) if n is not node)
            or check.fn is not getattr(check.program, "worker_fold", None)
            or any(k in check.program.effect_users or
                   k in check.program.operations and check.program.operations[k] not in OPERATIONS
                   for k in node.calls(check.program.static.targets))):
        check.unsupported(node, "a loop with effects outside a worker range fold")
    indices = fixed_range(node)
    if check.program.worker_induction or indices is None:
        return check.workers.induct(node, env, path, rules, body)
    for index in indices:
        local = dict(env)
        local[node.args[0].text] = check.ops.IntVal(index)
        check.statements(body, local, path, False)
        for key in env:
            env[key] = local[key]


@dataclass
class Batch:
    handle: object
    active: object
    job: Product


class Fold:
    def __init__(self, check):
        self.check = check
        self.batches = {}
        self.queue = []
        self.receipts = []
        self.failures = []
        self.completed = None
        self.number = None
        self.pending = None
        self.prefix = None

    def induct(self, node, env, path, rules, body):
        """One arbitrary admission, retirement, or matched pair.

        At index i the preceding i-lo jobs have been admitted exactly
        once. A retiring loop has counted the first i-lo confirmed values
        exactly once. No back edge may carry an error or a live draft.
        """
        c, ops = self.check, self.check.ops
        name, lower, upper = node.args[:3]
        if self.failures or self.prefix is not None or name.text in c.ghosts:
            c.unsupported(node, "mixed worker folds or a shadowed loop index")
        if any(k in c.program.stateful for bound in (lower, upper) for k in bound.calls()):
            c.unsupported(node, "worker operations in a range bound")
        lo = c.integer(c.expr(lower, env, path), lower)
        hi = c.integer(c.expr(upper, env, path), upper)
        entry = c.active(path)
        count = ops.If(lo < hi, hi-lo, 0)
        c.check_rules(rules, {**env, name.text: lo}, entry, "entry")
        i = c.fresh("usize", name)
        c.add(ops.Implies(entry, ops.And(lo <= i, i <= lo+count)))
        head, changed = c.loop_head(body, env, None)
        ops_used = [c.program.operations.get(k) for stmt in body for k in stmt.calls()]
        retiring = any(op in ("wait", "wait_for") for op in ops_used)
        width = ops_used.count("push")
        if (len(changed) != int(retiring) or (retiring and c.locals.get(next(iter(changed))) != "usize")):
            c.reject(node, "worker_total", "carry one usize total through the receipt loop")
        if retiring:
            total, = changed
            prefix = head[total]
            c.prove(ops.Implies(entry, env[total] == 0), node, "worker_total",
                    "the empty receipt prefix must have total zero")
            c.add(ops.Implies(ops.And(entry, i == lo), prefix == 0))
        head[name.text] = changed[name.text] = i
        c.heads.append((entry, node, changed))
        c.tables.heads = []
        for rule in rules:
            c.add(ops.Implies(entry, c.predicate(rule, head, c.initial)))
        c.tables.forward([i])
        taken = ops.And(entry, i < hi)
        part = Fold(c)
        part.number = i-lo
        if self.pending is not None:
            ready, issued, width = self.pending
            c.prove(ops.Implies(entry, ops.And(ready, issued == count)), node, "worker_sequence",
                    "retire exactly the submitted range")
            # Size and number were established on every dispatch back
            # edge. Other row contents are arbitrary in a split fold.
            job = part.job(c.program.worker_handler.params[0][1], node)
            job["#number"], job["#size"] = part.number, ops.IntVal(width)
            part.queue.append((taken, job))
        if retiring and not rules:
            # Infer the usual row-count invariant, with its own step
            # obligation below. Other reductions can give an invariant.
            c.add(ops.Implies(entry, prefix == (i-lo)*width))
        step = head.copy()
        c.workers = part
        try:
            c.statements(body, step, taken, False)
        finally:
            c.workers = self
        back = c.active(taken)
        if (len(part.queue) != 1 or len(part.receipts) != int(retiring)
                or len(part.batches) != int(self.pending is None)):
            c.reject(node, "worker_sequence", "submit one batch and retire one receipt per index")
        admitted, job = part.queue[0]
        complete = ops.And(admitted, *(ops.Implies(p, ok) for p, ok in part.failures),
                           *(success for _, success, _ in part.receipts))
        c.prove(ops.Implies(back, complete), node, "worker_unconfirmed",
                "only successful submissions and confirmed values can advance the fold")
        done = ops.And(entry, i >= hi)
        if retiring:
            value = part.receipts[0][2]
            part.account(step[total], [prefix, value], back, node)
            if not rules:
                c.prove(ops.Implies(back, step[total] == (i+1-lo)*width), node, "invariant_step",
                        "give a loop invariant for a total other than the row count")
            self.completed, self.prefix, self.pending = done, prefix, None
        else:
            c.prove(ops.Implies(back, job["#size"] == width), node, "worker_batch",
                    "each submitted batch must have the same number of rows")
            self.pending = done, count, width
        step[name.text] = i+1
        c.prove(ops.Implies(back, ops.And(i < i+1, i+1 <= hi)), node, "range_progress",
                "the receipt index must advance within the range")
        c.check_rules(rules, step, back, "step")
        # A successful early return cannot use the exit summary. Only the
        # false test at the induction head reaches the continuation.
        c.live = ops.And(c.live, ops.Not(back))
        env.update({key: head[key] for key in env})

    def job(self, ty, node, *, draft=False):
        c = self.check
        zero = c.ops.IntVal(0)
        slots = {"#number": zero if draft else c.fresh("usize", node),
                 "#size": zero if draft else c.fresh("usize", node)}
        if getattr(c.program, "worker_rows", False):
            for name, word in (("tag", "u32"), ("value", "usize")):
                view = c.borrowed(word, node)
                slots["#"+name] = replace(view, length=slots["#size"])
        return Product(ty, slots)

    def access(self, name, args, node, guard):
        c = self.check
        if (len(args) != (1 if name in ("size", "number") else 2) or not isinstance(args[0], Product)
                or args[0].ty != f'{c.program.effect_modules.get(NAME)}_Job'):
            c.reject(node, "contract_type", "expected a worker Job and a valid row index for row access")
        job = args[0]
        if name in ("size", "number"):
            return job["#"+name]
        index = c.integer(args[1], node)
        if guard is not None:
            c.prove(c.ops.Implies(guard, c.ops.And(0 <= index, index < job["#size"])), node,
                    "out_of_bounds", "the worker row may be outside its job")
        if name == "item":
            return Product(node.ty, {field: job["#"+field].data[index] for field in ("tag", "value")})
        return job["#"+name].data[index]

    def invoke(self, target, after, path):
        if target is getattr(self.check.program, "worker_fold", None):
            self.completed = self.check.ops.And(path, after["out"].ok)

    def call(self, name, node, env, path):
        c = self.check
        ops = c.ops
        args = node.args[1:]
        if node.kind == "implicit_call":
            c.unsupported(node, "an implicit worker receiver")
        if name == "start":
            workers, width = [c.expr(a, env, path) for a in args[:2]]
            result = c.fresh(node.ty, node)
            c.add(ops.Implies(result.ok, ops.And(0 < workers, workers <= prove_workers.LIMIT, width > 0)))
            self.failures.append((c.active(path), result.ok))
            return result
        if name == "stop":
            return None
        if name in ("size", "number", "item"):
            values = effect_logic.arguments(c, node, env, path)
            return self.access(name, values, node, c.active(path))
        if self.pending is not None or self.prefix is not None:
            c.unsupported(node, "worker dispatch outside the inductive ranges")
        if name == "reserve":
            result = c.fresh(node.ty, node)
            ty = c.program.worker_handler.params[0][1]
            self.batches[id(result.success)] = Batch(result.success, ops.And(c.active(path), result.ok),
                                                      self.job(ty, node, draft=True))
            self.failures.append((c.active(path), result.ok))
            return result
        if name in ("push", "send"):
            owner, dest = c.path(args[0]), c.path(args[-1])
            batch = self.batches.get(id(c.place(env, owner)))
            if not batch:
                c.unsupported(node, "a batch outside its reservation")
            row = c.expr(args[1], env, path) if name == "push" else None
            path = c.active(path)
            c.prove(ops.Implies(path, batch.active), node, "worker_batch", "the batch was already sent")
            from .contracts import update
            if name == "push":
                accepted = c.fresh("Bool", node)
                update(env, dest, accepted)
                self.failures.append((path, accepted))
                before = batch.job["#size"]
                take = ops.And(path, accepted)
                size = ops.If(take, before+1, before)
                for field in ("tag", "value"):
                    if (view := batch.job.get("#"+field)) is not None:
                        data = ops.If(take, ops.Store(view.data, before, row[field]), view.data)
                        batch.job["#"+field] = replace(view, data=data, length=size)
                batch.job["#size"] = size
                return None
            result = c.fresh(args[-1].ty, node)
            sent = result.tag == tuple(result.slots).index("Sent")
            c.add(ops.Implies(ops.And(path, sent), batch.job["#size"] > 0))
            # Admitted jobs are consecutively numbered. Require every
            # earlier slot to exist before assigning a concrete number.
            for admitted, _ in self.queue:
                c.prove(ops.Implies(path, admitted), node, "worker_sequence", "a previous submission may be missing")
            number = ops.IntVal(len(self.queue)) if self.number is None else self.number
            update(env, dest, replace(result, slots={**result.slots, "Sent": number}))
            batch.job["#number"] = number
            # The child can run as soon as the submission is accepted,
            # even if the dispatcher returns before asking for its reply.
            admitted = ops.And(path, sent)
            c.add(ops.Implies(admitted, number < c.program.bounds["usize"][1]-2))
            worker = c.program.worker_handler
            c.preconditions(node, worker, {worker.params[0][0]: batch.job}, admitted)
            self.queue.append((admitted, batch.job.copy()))
            self.failures.append((path, sent))
            batch.active = ops.And(batch.active, ops.Not(ops.And(path, sent)))
            return None
        if name == "wait_for":
            c.expr(args[1], env, path)
        return self.wait(node, c.active(path))

    def wait(self, node, path):
        c = self.check
        ops = c.ops
        index = len(self.receipts)
        if index >= len(self.queue):
            c.reject(node, "worker_sequence", "this wait has no corresponding submission")
        admitted, job = self.queue[index]
        for guard in [admitted, *(taken for taken, _, _ in self.receipts)]:
            c.prove(ops.Implies(path, guard), node, "worker_sequence",
                    "wait for each admitted chunk once, in order")
        worker = c.program.worker_handler
        actual = {worker.params[0][0]: job}
        event = c.fresh(node.ty, node)
        received = ops.And(path, event.tag == tuple(event.slots).index("Next"))
        receipt = event.slots["Next"]
        receipt["number"], receipt["rows"] = job["#number"], job["#size"]
        outcome = receipt["outcome"]
        confirmed = ops.And(received, outcome.tag == tuple(outcome.slots).index("Confirmed"))
        answer = outcome.slots["Confirmed"]
        for clause in worker.post:
            claim = c.predicate(clause, {**actual, "out": answer}, actual, owner=worker)
            c.add(ops.Implies(confirmed, claim))
        success = ops.And(confirmed, answer.tag == tuple(answer.slots).index("Value"))
        self.receipts.append((received, success, answer.slots["Value"]))
        return event

    def account(self, result, values, success, node):
        """Count the addends on the taken path, even when two replies both equal one.

        Use a separate arbitrary weight for each receipt. A correct fold
        adds each weight once for every choice. Control flow still uses
        the original row values, including the user's overflow guards.
        """
        from .replay_terms import Term
        c = self.check
        ops = c.ops
        weights = [(value, c.fresh("u8", node)) for value in values]
        zero = ops.IntVal(0)
        seen = {}

        def visit(term):
            local = isinstance(term, Term)
            key = id(term) if local else term.get_id()
            if key not in seen:
                if local:
                    op, args = term.op, term.args
                else:
                    op = {ops.Z3_OP_ADD: "+", ops.Z3_OP_ITE: "if"}.get(term.decl().kind())
                    args = term.children()
                if op == "+":
                    value = visit(args[0])+visit(args[1])
                elif op == "if":
                    value = ops.If(args[0], visit(args[1]), visit(args[2]))
                else:
                    value = next((weight for reply, weight in weights if reply.eq(term)), zero)
                seen[key] = value
            return seen[key]

        once = visit(result) == sum((w for _, w in weights), zero)
        c.prove(ops.Implies(success, ops.And(result == sum(values, zero), once)), node, "worker_total",
                "the total must count each confirmed chunk exactly once")

    def finish(self, after, exits):
        c = self.check
        if not hasattr(c.program, "worker_fold"):
            return
        ops = c.ops
        accepted = [ops.Implies(path, ok) for path, ok in self.failures]
        if c.fn is c.program.worker_fold:
            result = after["out"]
            complete = self.completed if self.prefix is not None else ops.And(
                *accepted, *(claim for _, claim, _ in self.receipts),
                ops.BoolVal(len(self.queue) == len(self.receipts) > 0))
            success = ops.And(exits, result.ok)
            c.prove(ops.Implies(success, complete), c.fn.body, "worker_unconfirmed",
                    "a complete fold needs a confirmed value for every submitted chunk")
            values = [self.prefix] if self.prefix is not None else [n for _, _, n in self.receipts]
            self.account(result.success, values, success, c.fn.body)
        elif c.fn.symbol == "main":
            if self.completed is None:
                c.unsupported(c.fn.body, "an indirect worker fold")
            complete = ops.And(self.completed, *accepted)
            # finish_program returns only the low byte to the caller.
            success = after["out"] % 256 == 0
            if "stdout" in c.streams:
                success = ops.Or(success, after["stdout"].length > 0)
            c.prove(ops.Implies(ops.And(exits, success), complete), c.fn.body,
                    "worker_unconfirmed", "a failed launch or fold cannot report success or print a total")
