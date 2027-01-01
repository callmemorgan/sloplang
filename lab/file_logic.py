"""A staged file publishes once. A failed read never supplies a partial value."""

from dataclasses import dataclass, replace
from hashlib import sha256
from pathlib import Path

from . import byte_logic, effect_logic, runtime_proof
from .data_types import Product
from .focus_proof import Failure
from .induction import preorder


NAME = "files"
OPERATIONS = (*effect_logic.OPERATIONS["fs"], *effect_logic.OPERATIONS["inspect"])
PREDICATES = {"published", "unpublished", "read_bytes"}
HELPERS = "a1e991d14a1c2d250582f79e6af01ec4cf6054b585de8245491f1127e8e34f76"


def source_digest():
    root = Path(__file__).resolve().parents[1] / "bootstrap"
    digest = sha256()
    for name in ("file_sink", "staging", "file_info", "descriptors", "stream", "inspect", "collections",
                 "win32_staging"):
        digest.update((root / (name+".h")).read_bytes().replace(b"\r\n", b"\n"))
    return digest.hexdigest()


def assumptions(used):
    yield ("Assumes stable paths and contents, private temporary names, no concurrent external changes, "
           "accurate byte counts, and positive errno values that fit in 31 bits.")
    if "create_new" in used:
        yield ('published(path,data) and unpublished(path) compare exact path bytes. They treat "x" and "./x" '
               'as different paths, even when both refer to the same file.')
        yield ("Assumes exclusive staging and atomic no-replace rename in the same directory. Only EIO, EINTR, "
               "or a late directory close error can hide publication, and CreationUnknown allows either outcome.")
        yield ("Cancellation may leave a temporary file behind. Publication does not call fsync or promise "
               "crash durability.")
    if "read_regular" in used:
        yield ("Assumes no-follow lookup pins each component and the readable descriptor keeps the same regular-"
               "file identity (device and inode). Reads return a prefix in order and zero at EOF.")


def verify(program):
    if source_digest() != HELPERS:
        raise ValueError("review changed file helpers and their model")
    # Bind the hand translation to the same headers and modules on every
    # replay. Prove the cursor and size invariants for the target width.
    ops, proof = runtime_proof.model("files", "QF_LIA", program.evidence)
    maximum = program.bounds["usize"][1]
    size, pos, n = ops.Ints("size pos n")
    at = ops.And(0 <= pos, pos < size, size <= maximum)
    request = ops.If(size-pos > 65536, 65536, size-pos)
    proof.prove("a short write extends the prefix without wrapping", ops.And(at, n > 0, n <= request),
                ops.And(pos < pos+n, pos+n <= size, pos+n <= maximum))
    code = ops.Int("code")
    proof.prove("the visibility bit fits alongside a system error", ops.And(0 < code, code < 2**31),
                ops.And(code*2 > 0, code*2+1 <= maximum))
    limit, retained, i = ops.Ints("limit retained i")
    head = ops.And(0 <= limit, limit <= maximum//2, 0 <= i, i <= retained, retained <= limit)
    left = limit-retained
    proof.prove("one extra byte distinguishes a full buffer from EOF", head,
                ops.And(1 <= left+1, left+1 <= maximum, limit+1 <= maximum))
    proof.prove("a retained chunk advances the bounded read", ops.And(head, 0 < n, n <= left),
                ops.And(i+1 <= retained+n, retained+n <= limit))
    proof.prove("the final iteration cannot retain another byte", ops.And(head, i == limit), left == 0)
    return {"runtime_helpers_sha256": HELPERS, "model_checks": len(proof.goals),
            "read_limit": maximum//2, "publication": "atomic_no_replace", "durability": False}


@dataclass
class Stage:
    handle: object
    site: object
    path: object
    live: object
    error: object
    data: object


class Files:
    def __init__(self, check):
        self.check = check
        self.stages = {}
        self.borrowed = set()
        self.events = []

    def enter(self, fn, env, site, *, caller=None, path=None):
        c = self.check
        for param, ty, mode in fn.params:
            if ty != c.program.new_file:
                continue
            handle = env[param]
            if caller is None:
                # Prove the helper independently, even if all its current
                # callers supply clean files or the same literal prefix.
                error = c.fresh("usize", site)
                c.add(error < 2**31)
                stage = Stage(handle, site, c.fresh("Bytes", site), c.ops.BoolVal(True), error, c.trace(site))
            else:
                stage = caller.open(handle, path, site)
                if mode == "values":
                    # Transfer only on paths that actually reach the call.
                    stage.live = c.ops.And(stage.live, c.ops.Not(path))
                    stage = replace(stage, live=path, site=fn.node)
            self.stages[id(handle)] = stage
            if mode == "shared":
                self.borrowed.add(id(handle))

    def abstract(self, fn, env, site):
        # Allocate a slot for each possible operation, including those
        # behind a guard. Absent slots model paths that bypass the call.
        c = self.check
        if site is fn.node:
            self.enter(fn, env, site)
        elif fn.symbol in c.program.file_helpers:
            return  # invoke constructs the concrete, guarded events below.
        if not any(n.kind == "call" and n.args[0].text in PREDICATES
                   for clause in fn.post for n in preorder(clause)):
            return
        kinds = c.program.file_slots.get(fn.symbol, ())
        # A promise of no publication also rules out an alternative body
        # that publishes a file, even when this body only cancels one.
        if site is fn.node and "finish_new" not in kinds and any(
                n.kind == "call" and n.args[0].text == "unpublished" for clause in fn.post for n in preorder(clause)):
            kinds = (*kinds, "finish_new")
        env["#files"] = [(kind, c.fresh("Bool", site), c.fresh("Bytes", site), c.trace(site)) for kind in kinds]

    def invoke(self, target, after, path, node):
        c = self.check
        if target.symbol in c.program.file_helpers:
            return self.replay(target, after, path, node)
        # An abstract callee without a file clause still has arbitrary
        # effects. Never turn a missing promise into a promise of silence.
        for i, kind in enumerate(c.program.file_slots.get(target.symbol, ())):
            if "#files" in after:
                _, present, name, data = after["#files"][i]
            else:
                present, name, data = c.fresh("Bool", node), c.fresh("Bytes", node), c.trace(node)
            self.events.append((kind, c.ops.And(path, present), name, data))

    def replay(self, fn, after, path, node):
        """Evaluate the checked helper in a new lexical frame in this proof."""
        from .contracts import merge
        c = self.check
        local = Files(c)
        local.enter(fn, after, node, caller=self, path=path)
        actual = {name: after[name] for name, _, _ in fn.params}
        # Keep the caller's solver, evidence, fresh-name supply and proof
        # budget. A return or ? here leaves just this activation.
        frame = dict(fn=fn, scope=fn, initial=actual, live=path, default=after.get("out"),
                     files=local, streams=c.program.output.used[fn.symbol], returns=[], calls=[],
                     locals={}, ghosts={}, heads=[], jumps=[], ranged=set())
        saved = {key: getattr(c, key) for key in frame}
        c.__dict__.update(frame)
        try:
            env = {**actual, **{name: c.literal(b"") for name in c.streams}}
            result = c.body(fn.body, env, path, fn.result != "Unit")
            changes = c.outputs(env, result)
            exits = c.live
            for taken, change in c.returns:
                changes = merge(c.ops, taken, change, changes)
                exits = c.ops.Or(exits, taken)
            after.update(changes)
            returned = local.finish(after, exits)
        finally:
            c.__dict__.update(saved)
        self.events.extend(local.events)
        if returned is not None:
            returned.site = node
            self.stages[id(returned.handle)] = returned

    def predicate(self, node, env, evaluate):
        c, args = self.check, node.args
        op = args[0].text
        if "#files" not in env or len(args) != (2 if op == "unpublished" else 3):
            c.reject(node, "contract_type", f"use {op} with a path" +
                     ("" if op == "unpublished" else " and bytes") + " in an ensures clause")
        path, *data = [c.require_bytes(evaluate(arg), arg) for arg in args[1:]]
        events = []
        for kind, present, name, content in env["#files"]:
            if (kind == "read_regular") == (op == "read_bytes"):
                same = [byte_logic.equal(c.ops, content, data[0])] if data else []
                events.append(c.ops.And(present, byte_logic.equal(c.ops, name, path), *same))
        any_match = c.ops.Or(*events)
        return c.ops.Not(any_match) if op == "unpublished" else any_match

    def finish(self, after, exits):
        c = self.check
        after["#files"] = self.events
        owners = []
        for key, stage in self.stages.items():
            if key in self.borrowed:
                c.prove(c.ops.Implies(exits, stage.live), c.fn.body, "closed_file",
                        "a borrowed file must remain open")
            else:
                owners.append(stage)
        if c.fn.symbol in c.program.file_returns:
            return self.transfer(owners, after, exits)
        for stage in owners:
            c.prove(c.ops.Not(c.ops.And(exits, stage.live)), stage.site, "unclosed_file",
                    "finish or cancel the staged file on every path")
        if ((c.fn.symbol == "main" or c.fn.public) and c.fn.result == "usize" and
                any(n.kind == "call" and n.args[0].text == "unpublished"
                    for clause in c.fn.post for n in preorder(clause))):
            # A published branch can constrain out while a disjunction
            # with unpublished(path) admits every status on cancellation.
            # Hold the actual events fixed on *each* returning path.
            ops = c.ops
            status = ops.Int("file_status")
            changed = {**after, "out": status}
            promises = ops.And(*(c.predicate(rule, changed, c.initial) for rule in c.fn.post))
            valid = ops.And(0 <= status, status <= c.program.bounds["usize"][1])
            arbitrary = ops.ForAll(status, ops.Implies(valid, promises))
            c.prove(ops.Implies(exits, ops.Not(arbitrary)), c.fn.body, "vacuous_postcondition",
                    "the contract does not constrain out on every file outcome", output="out")

    def transfer(self, owners, after, exits):
        # Opaque payloads lose Python identity when two returns merge.
        # Linearity and this count identify exactly one outgoing owner
        # on success, even when different branches created different files.
        from .contracts import merge
        c, ops = self.check, self.check.ops
        direct = c.fn.result == c.program.new_file
        ok = ops.BoolVal(True) if direct else after["out"].ok
        count = sum((ops.If(s.live, 1, 0) for s in owners), ops.IntVal(0))
        c.prove(ops.Implies(exits, count == ops.If(ok, 1, 0)), c.fn.body, "unclosed_file",
                "return exactly one open file on success and close every file on failure")
        handle = Product(c.program.new_file, {})
        after["out"] = handle if direct else replace(after["out"], success=handle)
        path, data, error = c.literal(b""), c.literal(b""), ops.IntVal(0)
        if owners:
            path, data, error = owners[0].path, owners[0].data, owners[0].error
        for stage in owners[1:]:
            path = merge(ops, stage.live, stage.path, path)
            data = merge(ops, stage.live, stage.data, data)
            error = ops.If(stage.live, stage.error, error)
        return Stage(handle, c.fn.node, path, ops.And(exits, ok), error, data)

    def open(self, handle, path, node):
        c = self.check
        stage = self.stages.get(id(handle))
        if not stage:
            c.unsupported(node, "a staged file without a known owner")
        c.prove(c.ops.Implies(path, stage.live), node, "closed_file", "the staged file must still be open")
        return stage

    def call(self, name, node, args, path):
        from .contracts import Outcome, merge
        c = self.check
        ops = c.ops
        success, error = c.program.results[node.ty]
        ok = c.fresh("Bool", node)
        code = c.fresh("usize", node)
        c.add(code > 0, code < 2**31)
        file_error = f'{c.program.effect_modules["io"]}_FileError'

        def cause(filename, status=code):
            return Product(file_error, {"path": filename, "code": status})

        if name == "read_regular":
            filename, limit = args
            data = c.fresh("Bytes", node)
            c.add(ops.Implies(ok, ops.And(data.length <= limit, data.length <= c.program.bounds["isize"][1])))
            self.events.append((name, ops.And(path, ok), filename, data))
            problem = c.fresh(error, node)
            failure = problem.slots["ReadFailed"]
            failure = replace(failure, slots={k: cause(filename) for k in failure.slots})
            return Outcome(ok, data, replace(problem, slots={"ReadFailed": failure, "TooLarge": filename}))
        if name == "create_new":
            handle = Product(success, {})
            # Keep the handle alive as long as its identity can be used.
            self.stages[id(handle)] = Stage(handle, node, args[0], ops.And(path, ok), ops.IntVal(0), c.literal(b""))
            return Outcome(ok, handle, cause(args[0]))
        stage = self.open(args[0], path, node)
        sticky = ops.If(stage.error != 0, stage.error, code)
        c.add(ops.Implies(ok, stage.error == 0))
        if name == "write_chunk":
            part = args[1]
            c.add(ops.Implies(ops.And(stage.error == 0, part.length == 0), ok))
            stage.error = ops.If(ops.And(path, ops.Not(ok)), sticky, stage.error)
            # On a failed write a private prefix may remain. Its sticky
            # error prevents any publication, so only clean prefixes matter.
            stage.data = merge(ops, path, byte_logic.concat(ops, stage.data, part), stage.data)
            return Outcome(ok, None, cause(stage.path, sticky))

        stage.live = ops.And(stage.live, ops.Not(path))
        if name == "cancel_new":
            return Outcome(ok, None, cause(stage.path, sticky))
        problem = c.fresh(error, node)
        unknown = problem.tag == tuple(problem.slots).index("CreationUnknown")
        c.add(ops.Implies(stage.error != 0, ops.Not(unknown)))
        installed = ops.Or(ok, ops.And(unknown, c.fresh("Bool", node)))
        self.events.append((name, ops.And(path, installed), stage.path, stage.data))
        return Outcome(ok, None, replace(problem, slots={k: cause(stage.path, sticky) for k in problem.slots}))


def slots(program, order):
    """Count only the slots a function can actually emit, before checking any caller."""
    program.file_slots = {}
    program.new_file = f'{program.effect_modules["fs"]}_NewFile' if "fs" in program.effect_modules else None
    program.file_returns = {s for s, f in program.functions.items()
                            if f.result == program.new_file or
                            (f.result in program.results and program.results[f.result][0] == program.new_file)}
    program.file_helpers = set(program.file_returns)
    for symbol in order:
        fn = program.functions[symbol]
        files = [mode for _, ty, mode in fn.params if ty == program.new_file]
        if files:
            program.file_helpers.add(symbol)
        if symbol in program.file_helpers:
            if (files.count("shared") > 1 or any(mode.startswith("exclusive") for _, _, mode in fn.params)
                    or any(n.kind in ("loop", "range_loop") for n in preorder(fn.body))):
                program.reject(fn, fn.node, "unsupported_effect",
                               "use one shared file at a time and no mutable parameters or loops in a file helper")
        elif symbol not in program.effect_users:
            continue
        if symbol in program.recursive:
            program.reject(fn, fn.node, "unsupported_effect", "a recursive call with file or worker effects")
        kinds = []
        for name in fn.body.calls(program.static.targets):
            operation = program.operations.get(name)
            if operation in ("finish_new", "read_regular"):
                kinds.append(operation)
            kinds.extend(program.file_slots.get(name, ()))
            if len(kinds) > 32:
                raise Failure("proof_limit", "too many file operations in one call")
        program.file_slots[symbol] = tuple(kinds)
