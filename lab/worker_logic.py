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
            "handler": worker.name, "fold": fold.name, "success": "all_confirmed_once"}


def unroll(check, node, env, path):
    """Check each iteration of a small fixed fold with a separate receipt."""
    rules, measure, body = loop_parts(node)
    if (measure or rules or any(n.kind != "number" for n in node.args[1:3])
            or any(n.kind in ("break", "continue", "loop", "range_loop") for n in preorder(node) if n is not node)
            or check.fn is not getattr(check.program, "worker_fold", None)
            or any(k in check.program.effect_users or
                   k in check.program.operations and check.program.operations[k] not in OPERATIONS
                   for k in node.calls(check.program.static.targets))):
        check.unsupported(node, "a loop with effects outside a fixed worker fold")
    lo, hi = (int(n.args[0].text) for n in node.args[1:3])
    if not 1 <= hi-lo <= 8:
        check.unsupported(node, "a worker fold outside the range of one to eight iterations")
    for index in range(lo, hi):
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
            number = ops.IntVal(len(self.queue))
            update(env, dest, replace(result, slots={**result.slots, "Sent": number}))
            batch.job["#number"] = number
            # The child can run as soon as the submission is accepted,
            # even if the dispatcher returns before asking for its reply.
            admitted = ops.And(path, sent)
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

    def contributions(self, result):
        """Count the addends on the taken path, even when two replies both equal one.

        Use a separate arbitrary weight for each receipt. A correct fold
        adds each weight once for every choice. Control flow still uses
        the original row values, including the user's overflow guards.
        """
        from .replay_terms import Term
        c = self.check
        ops = c.ops
        weights = [(value, c.fresh("u8", c.fn.body)) for _, _, value in self.receipts]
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

        return visit(result) == sum((w for _, w in weights), zero)

    def finish(self, after, exits):
        c = self.check
        if not hasattr(c.program, "worker_fold"):
            return
        ops = c.ops
        accepted = [ops.Implies(path, ok) for path, ok in self.failures]
        if c.fn is c.program.worker_fold:
            result = after["out"]
            complete = ops.And(*accepted, *(claim for _, claim, _ in self.receipts),
                               ops.BoolVal(len(self.queue) == len(self.receipts) > 0))
            success = ops.And(exits, result.ok)
            c.prove(ops.Implies(success, complete), c.fn.body, "worker_unconfirmed",
                    "a complete fold needs a confirmed value for every submitted chunk")
            total = sum((n for _, _, n in self.receipts), ops.IntVal(0))
            once = self.contributions(result.success)
            c.prove(ops.Implies(success, ops.And(result.success == total, once)), c.fn.body, "worker_total",
                    "the total must count each confirmed chunk exactly once")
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
