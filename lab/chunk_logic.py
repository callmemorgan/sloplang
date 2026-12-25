"""Verify a sum_chunks call for every possible delimiter-aligned chunk."""

from dataclasses import replace

if __package__:
    from . import byte_logic, storage
    from .induction import preorder
else:
    import byte_logic
    import storage
    from induction import preorder


FOLDS = ("sum_chunks", "try_sum_chunks")


def visitor(node):
    if node.kind != "call" or node.args[0].text not in FOLDS:
        return None
    if (len(node.args) != 6 or node.args[-1].kind != "variable"
            or len(node.args[-1].args) != 1 or node.args[-1].args[0].kind != "NAME"):
        raise ValueError("invalid chunk visitor in proof input")
    return node.args[-1].args[0].text


def shareable(program, ty, seen):
    if ty in seen:
        return True  # Cycles are rejected by the layout pass.
    if storage.element(ty):
        return False
    if ty in program.bounds or ty in ("Bool", "Bytes") or ty in program.markers:
        return True
    if ty in program.records:
        fields = program.records[ty].values()
    elif ty in program.unions:
        fields = program.unions[ty].values()
    elif ty in program.options:
        fields = program.options[ty][1:]
    elif ty in program.results:
        fields = program.results[ty]
    else:
        return False
    seen.add(ty)
    return all(shareable(program, item, seen) for item in fields if item)


def dispatchers(functions, folds=FOLDS):
    edges = {name: set(fn.body.calls()) for name, fn in functions.items()}
    active = {name for name, calls in edges.items() if not calls.isdisjoint(folds)}
    while True:
        added = {name for name, calls in edges.items() if not calls.isdisjoint(active)} - active
        if not added:
            return active
        active.update(added)


def plan(program):
    sites = [(fn, node, symbol) for fn in program.functions.values()
             for node in preorder(fn.body) if (symbol := visitor(node))]
    if not sites:
        return None
    if __package__:
        from . import prove_chunks, prove_receipts
    else:
        import prove_chunks
        import prove_receipts
    rows = []
    supervised = False
    for fn, site, symbol in sites:
        worker = program.functions.get(symbol)
        if (worker is None or worker.result != "usize" or len(worker.params) != 3
                or any(mode != "values" for _, _, mode in worker.params)
                or worker.params[1][1] != "Bytes" or worker.params[2][1] != "usize"):
            program.reject(fn, site, "worker_signature", "expected a named (context, Bytes, usize) -> usize worker")
        if not shareable(program, worker.params[0][1], set()):
            program.reject(fn, site, "worker_context", "the shared context must contain only immutable values")
        if not worker.post:
            program.reject(fn, site, "worker_contract", "a chunk worker needs a result contract")
        if set(worker.effects) - {"state", "alloc", "io"} or "stderr" in program.output.writes[symbol]:
            program.reject(fn, site, "worker_effect", "the worker needs local state and ordered output only")
        if site.args[0].text == "try_sum_chunks":
            supervised = True
            if program.results.get(site.ty) != ["usize", "usize"]:
                program.reject(fn, site, "worker_result", "expected Result[usize,usize]")
            if worker.effects or program.output.writes[symbol]:
                program.reject(fn, site, "worker_effect", "try_sum_chunks needs a pure worker")
        rows.append({"operation": site.args[0].text, "function": fn.name, "file": program.paths[fn.file],
                     "visitor": worker.name, "visitor_file": program.paths[worker.file],
                     "start": site.start, "end": site.end})
    try:
        model = prove_chunks.check(program.data["usize_bits"], program.evidence)
        if supervised:
            model["supervision"] = prove_receipts.check(program.data["usize_bits"], program.evidence)
    except (ValueError, OSError) as exc:
        program.reject(sites[0][0], sites[0][1], "chunk_model", str(exc))
    return {**model, "calls": rows, "requires_successful_synchronization": True,
            "requires_successful_allocation": supervised or any(program.output.writes[s] for _, _, s in sites)}


def count_candidates(ops, context, delimiter, worker):
    # The needle must not depend on an arbitrary chunk or its offset.
    # Every guess is independently checked against the worker's contract.
    if not any(n.kind == "call" and n.args[0].text == "count_byte"
               for clause in worker.post for n in preorder(clause)):
        return
    def constants(value):
        if ops.is_int(value):
            yield value
        if isinstance(value, dict):
            for v in value.values():
                yield from constants(v)
    yield from constants(context)
    yield delimiter
    for clause in worker.post:
        for n in preorder(clause):
            if n.kind == "call" and n.args[0].text == "count_byte" and n.args[2].kind == "number":
                yield ops.IntVal(n.args[2].args[0].text)


def fold(check, node, env, path, symbol):
    ops = check.ops

    if __package__:
        from . import prove_chunks
    else:
        import prove_chunks
    program = check.program
    worker = program.functions[symbol]
    source, delimiter, _, context = (check.expr(arg, env, path) for arg in node.args[1:5])
    check.require_bytes(source, node)
    path = check.active(path)
    lo = check.fresh("usize", node)
    hi = check.fresh("usize", node)
    n = source.length
    part = replace(source, start=source.start+lo, length=hi-lo, literal=None, encoding=None, parts=(), fixed=False)
    # Overapproximate the runtime split. It always consumes at least one
    # byte and ends at a delimiter or EOF. Empty input invokes no worker.
    def boundary(i):
        return source.data[source.start+i-1] == delimiter
    possible = ops.And(path, lo < hi, hi <= n,
                      ops.Or(lo == 0, ops.And(lo >= prove_chunks.CHUNK, boundary(lo))),
                      ops.Or(hi == n, ops.And(hi-lo >= prove_chunks.CHUNK, boundary(hi))))
    actual = dict(zip((p[0] for p in worker.params), (context, part, lo), strict=True))
    check.windows.append((possible, worker.name, lo, hi))
    for clause in worker.pre:
        check.prove(ops.Implies(possible, check.predicate(clause, actual, owner=worker)), node,
                    "precondition", f"a chunk may violate {worker.name}'s precondition",
                    callee=worker.name, args=actual, contract_file=program.paths[worker.file],
                    goal=program.source(worker, clause))
    check.induction_call(node, worker, actual, possible)
    contribution = check.fresh("usize", node)
    after = {**actual, "out": contribution}
    check.add_streams(worker, after, node)
    for clause in worker.post:
        check.add(ops.Implies(possible, check.predicate(clause, after, actual, owner=worker)))
    check.prove(ops.Implies(possible, contribution <= part.length), node, "chunk_sum",
                "the worker must contribute at most the number of bytes in its chunk",
                outcome={"length": part.length, "contribution": contribution})

    def entails(fact):
        check.obligations += 1
        # A summary can replace an entire fold, so its justification
        # must be in the certificate alongside the worker obligations.
        if program.evidence is not None:
            return check.model(ops.Not(fact), node, possible) is None
        # An inconclusive optimization never establishes an equality.
        return check.solver.check(*check.terms([possible, ops.Not(fact)])) == ops.unsat

    if "stdout" in program.output.writes[symbol]:
        written = after["stdout"]
        # sl_print_bytes doubles the worker buffer. Even the rounded
        # allocation must fit PTRDIFF_MAX, not only its live prefix.
        maximum = 1 << (program.data["usize_bits"]-2)
        check.prove(ops.Implies(possible, written.length <= maximum),
                    node, "chunk_output_limit", "the worker's buffered output may be too large",
                    outcome={"length": written.length, "limit": ops.IntVal(maximum)})
        if not entails(written.length == 0):
            check.prove(ops.Implies(possible, byte_logic.equal(ops, written, part)), node, "chunk_output",
                        "a printing worker must copy its entire chunk in order")
            env["stdout"] = byte_logic.concat(check.ops, env["stdout"], source)
    check.windows.pop()
    # The empty prefix contributes zero. These summaries compose across
    # any number of contiguous chunks and any order of worker completion.
    if entails(contribution == part.length):
        total = n
    elif entails(contribution == 0):
        total = ops.IntVal(0)
    else:
        for needle in count_candidates(ops, context, delimiter, worker):
            if entails(contribution == check.counts(check, part, needle)):
                total = check.counts(check, source, needle)
                break
        else:
            total = check.fresh("usize", node)
            check.add(ops.Implies(path, total <= n))
            check.reductions.append((path, worker.name))
    if node.args[0].text == "sum_chunks":
        return total

    # Even a total, pure worker can disappear between publication and
    # acknowledgement. Only an empty input is guaranteed to succeed.
    result = check.fresh(node.ty, node)
    failed = ops.And(path, ops.Not(result.ok))
    offset = result.error
    check.add(ops.Implies(failed,
                         ops.And(offset < n, ops.Or(offset == 0,
                               ops.And(offset >= prove_chunks.CHUNK, boundary(offset))))))
    check.losses.append((failed, worker.name, offset))
    return replace(result, success=total)
