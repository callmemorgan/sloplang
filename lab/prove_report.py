"""Prove the report's loop and storage obligations over emitted code.

The induction is over input length, never a bounded unrolling. A live
allocation here is one logical vector backing store. Successful realloc
changes its capacity or address and preserves exactly one owner.
"""

import argparse
from dataclasses import asdict, dataclass, replace
import json
import subprocess
import sys

import z3

from lab import prove_vector, report_flow
from lab.prove_range import OPTIONS, Proof


def count(flag):
    return z3.If(flag, 1, 0)


@dataclass(frozen=True)
class Storage:
    """One output prefix, plus its ownership after a successful return."""

    local: object
    returned: object
    acquired: object
    released: object
    length: object
    values: z3.ArrayRef
    writes: object = 0
    intact: object = True

    def balanced(self):
        return z3.And(self.intact, z3.Not(z3.And(self.local, self.returned)),
                      self.acquired == self.released + count(self.local) + count(self.returned))

    def actions(self, events, value=None):
        s = self
        for event in events:
            if event == "drop_input":
                # Even after the view expires, the slot is only borrowed.
                s = replace(s, intact=False)
            elif event == "drop_prefix":
                s = replace(s, local=False, length=0, released=s.released + count(s.local))
            elif event == "append" and value is not None:
                s = replace(s, acquired=s.acquired + count(z3.Not(s.local)), local=True,
                            values=z3.Store(s.values, s.length, value), length=s.length + 1,
                            writes=s.writes + 1)
            else:
                raise ValueError(f"unexpected report action {event}")
        return s

    def transfer(self, operation):
        if operation == "take":
            return replace(self, local=False, returned=self.local, length=0)
        if operation == "copy":
            return replace(self, returned=self.local)
        if operation != "none":
            raise ValueError("unexpected output transfer")
        return self


def prefix(collected, k, values):
    size = k if collected else 0
    live = size > 0
    return Storage(live, False, count(live), 0, size, values)


def check_consumer(loop, bits):
    proof = Proof("QF_AUFLIA")
    maximum = 2**bits - 1
    ptrdiff = maximum // 2
    width = bits // 8
    row_width = width * 2
    n, i, k, j = z3.Ints("n i kept j")
    status, ms, seed, total = z3.Ints("status ms seed total")
    old = z3.Array("prefix", z3.IntSort(), z3.IntSort())
    fits = z3.And(n >= 0, n * row_width <= ptrdiff, 0 <= seed, seed <= maximum)

    def invariant(position, hits, acc, storage):
        # k counts the selected rows in the processed prefix. The sum-only
        # path keeps the ghost count but owns no vector. A new vector has
        # no storage until its first successful append.
        size = hits if loop.collects else 0
        return z3.And(fits, 0 <= hits, hits <= position, position <= n,
                      seed <= acc, acc <= maximum, z3.Implies(hits == 0, acc == seed),
                      storage.balanced(), storage.length == size,
                      storage.local == (size > 0), storage.acquired == count(size > 0),
                      storage.released == 0, z3.Not(storage.returned))

    proof.prove("entry owns no output storage", fits,
                invariant(0, 0, seed, prefix(loop.collects, 0, old)))
    state = prefix(loop.collects, k, old)
    inv = invariant(i, k, total, state)
    guard = i <= n if loop.inclusive else i < n
    body = z3.And(inv, guard)
    proof.prove("borrowed row lies entirely in the input and index can advance", body,
                z3.And(0 <= i, i < n, (i+1)*row_width <= n*row_width, i+1 <= maximum,
                       n-(i+1) < n-i, n-(i+1) >= 0))
    row = z3.And(body, 0 <= status, status < 2**32, 0 <= ms, ms <= maximum)
    # The surrounding C is pinned, including parse_status, is_server_error,
    # duration, add and the bodies which pass these two exact callbacks.
    keep = z3.And(100 <= status, status < 600, status >= 500)
    proof.prove("selected exactly the 5xx rows", row,
                keep == z3.And(500 <= status, status < 600))
    proof.prove("skip preserves the prefix and total", z3.And(row, z3.Not(keep)),
                invariant(i + 1, k, total, state))

    selected = z3.And(row, keep)
    prepared = state.actions(loop.before_step, ms)
    proof.prove("step sees the original prefix before any write", selected,
                z3.And(prepared.writes == 0, invariant(i, k, total, prepared)))
    if loop.sums:
        overflow = ms > maximum - total
        proof.prove("checked step detects the first out-of-range addition", selected,
                    z3.And(0 <= maximum-total, overflow == (total + ms > maximum)))
        failed = prepared.actions(loop.failure)
        safe_exit = z3.And(failed.balanced(), z3.Not(failed.local), z3.Not(failed.returned),
                           failed.acquired == failed.released,
                           failed.released == (count(k > 0) if loop.collects else 0),
                           failed.writes == 0, i < n, total + ms > maximum)
        # Include the general seeded call. A nonzero seed can fail before
        # any successful selection, when the local vector is still empty.
        proof.prove("early error with empty prefix", z3.And(selected, overflow, k == 0), safe_exit)
        proof.prove("early error releases the prefix once", z3.And(selected, overflow, k > 0), safe_exit)
        success = z3.And(selected, z3.Not(overflow))
        new_total = total + ms
    else:
        success, new_total = selected, total
    after = prepared.actions(loop.after_step, ms)
    proof.prove("successful step advances and maintains exclusive ownership", success,
                z3.And(invariant(i + 1, k + 1, new_total, after),
                       after.writes == int(loop.collects)))
    if loop.collects:
        proof.prove("append fits a target allocation and stores the selected duration", success,
                    z3.And((k+1)*width <= ptrdiff, after.values[k] == ms))
        proof.prove("each previously selected duration stays in order",
                    z3.And(success, 0 <= j, j < k), after.values[j] == old[j])

    # The recognizer checks the closing scope, including both use sites of
    # v_items, before this transfer. A shallow copy would leave two owners.
    done = z3.And(inv, z3.Not(guard))
    moved = state.transfer(loop.transfer)
    proof.prove("normal exit finishes the input and transfers at most one owner", done,
                z3.And(i == n, moved.balanced(), z3.Not(moved.local),
                       moved.returned == state.local))
    returned = moved.actions(loop.success)
    proof.prove("cleanup preserves the caller's result and the borrowed input", done,
                z3.And(returned.balanced(), z3.Not(returned.local),
                       returned.returned == state.local, returned.released == 0))
    if loop.collects:
        proof.prove("each returned slot is live and readable by the caller",
                    z3.And(done, 0 <= j, j < k),
                    z3.And(returned.returned, returned.released == 0, j + 1 <= maximum,
                           (j+1)*width <= k*width, k*width <= ptrdiff))
    return proof.goals


def check_caller(caller):
    """Check the example's cleanup for either outcome of the report call."""
    proof = Proof("QF_LIA")
    stored = z3.Bool("output_has_storage")
    # The sample constructs four rows. Generalize its match to any valid
    # owned result or error, including an empty result and a failed step.
    if "drop_result" in caller.end:
        raise ValueError("result owner used outside its match arm")
    for ok, branch in [(True, caller.ok), (False, caller.err)]:
        rows, result = True, z3.And(ok, stored)
        released_rows = released_result = 0
        for event in branch + caller.end:
            if event == "drop_rows":
                released_rows += count(rows)
                rows = False
            elif event == "drop_result" and ok:
                released_result += count(result)
                result = False
            else:
                raise ValueError("result owner used outside its match arm")
        proof.prove("caller cleanup on " + ("Ok" if ok else "Err"), z3.BoolVal(True),
                    z3.And(z3.Not(rows), z3.Not(result), released_rows == 1,
                           released_result == count(z3.And(ok, stored))))
    return proof.goals


def check_bodies(bodies, widths):
    caller = report_flow.caller(bodies["main"])
    loops = [report_flow.consumer(name, bodies[name]) for name in report_flow.CONSUMERS]
    checks = {bits: {loop.name: check_consumer(loop, bits) for loop in loops} for bits in widths}
    return {"consumers": [asdict(loop) for loop in loops], "caller": asdict(caller),
            "checks": checks, "caller_checks": check_caller(caller)}


def verify(compiler=None):
    sources = report_flow.source_digests()
    if report_flow.scalar_digest() != report_flow.SCALARS:
        raise ValueError("review changed checked arithmetic")
    vector = prove_vector.verify()
    targets = {}
    for target, widths in (("native", [32, 64]), ("wasm32-wasi", [32])):
        bodies, digest = report_flow.extract(compiler, target)
        targets[target] = {"generated_c_sha256": digest, **check_bodies(bodies, widths)}
    if report_flow.source_digests() != sources:
        raise ValueError("report sources changed during verification")
    return {
        "proved": "report loop and cleanup model",
        "targets": targets,
        "source_sha256": sources,
        "vector_helpers_sha256": vector["runtime_helpers_sha256"],
        "solver": {"z3": z3.get_version_string(), "logic": "QF_AUFLIA and QF_LIA", **OPTIONS},
        "requires": ["valid input storage, exclusive output storage, size_t and ptrdiff_t of matching width",
                     "Request occupies two target words and every duration occupies one"],
        "assumes": ["the recognizer, hand translation, vector arithmetic model and Z3",
                    "allocation succeeds, preserves live slots and cannot alias live input",
                    "take clears the source, drop frees a live vector and clears it",
                    "stack guards and printing complete normally without changing vector ownership"],
        "unproved": ["arbitrary programs, allocator implementation, exhaustion, traps and process termination",
                     "C language semantics, correctness of either compiler and machine code"],
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--compiler", type=str)
    try:
        print(json.dumps(verify(parser.parse_args().compiler), indent=2))
    except (OSError, ValueError, subprocess.SubprocessError, z3.Z3Exception) as error:
        print(json.dumps({"error": str(error)}), file=sys.stderr)
        sys.exit(1)
