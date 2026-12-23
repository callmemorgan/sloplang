"""Safety of the reviewed delimiter partition and in-order publication model."""

from hashlib import sha256
from pathlib import Path
import json

if __package__:
    from .runtime_proof import model
else:
    from runtime_proof import model


CHUNK = 256 * 1024
WORKERS = 32
ROOT = Path(__file__).resolve().parents[1]
MODEL = "3e32ada7f989adbe401e64ca0bc52f974d81767ab072dba61a1ca24bfe42bb81"


def source_digest():
    fingerprint = sha256()
    for path in ("compiler/parallel.slop", "compiler/effects.slop", "bootstrap/chunks.h",
                 "bootstrap/byte_search.h"):
        fingerprint.update((ROOT / path).read_bytes().replace(b"\r\n", b"\n"))
    runtime = (ROOT / "bootstrap/runtime.h").read_bytes().replace(b"\r\n", b"\n")
    for first, end in ((b"#define SLOP_OUTPUT_GROUPS", b"static inline void sl_write_byte("),
                       (b"static inline Bytes slice(", b"\n}")):
        start = runtime.index(first)
        fingerprint.update(runtime[start:runtime.index(end, start)])
    return fingerprint.hexdigest()


def boundary(ops, n, base, hit):
    return ops.If(n-base <= CHUNK, n, ops.If(hit < n, hit+1, n))


def publish(turn, first):
    return turn == first


def jobs(ops, request, cores, possible):
    automatic = ops.If(cores <= 0, 1, ops.If(cores > 8, 8, cores))
    chosen = ops.If(request == 0, automatic, request)
    capped = ops.If(chosen > WORKERS, WORKERS, chosen)
    return ops.If(capped > possible, possible, capped)


def check_width(bits, evidence=None):
    ops, p = model("chunks", "QF_LIA", evidence)
    maximum = (1 << bits)-1
    n, base, hit = ops.Ints("size base hit")
    active = ops.And(0 <= base, base < n, n <= maximum)
    search = base + CHUNK - 1
    scan = ops.And(active, n-base > CHUNK)
    p.prove("the delimiter search begins inside the input", scan,
            ops.And(base <= search, search < n, search <= maximum))
    # find_byte returns its first hit or the end. The exact choice of hit
    # is immaterial to the partition, apart from the delimiter at a hit.
    claim = ops.And(active, ops.Implies(n-base > CHUNK, ops.And(search <= hit, hit <= n)))
    end = boundary(ops, n, base, hit)
    p.prove("each claim consumes a nonempty in-bounds interval", claim, ops.And(base < end, end <= n))
    p.prove("claiming the next interval makes progress", claim,
            ops.And(n-end >= 0, n-end < n-base))
    p.prove("an interior boundary includes the delimiter", ops.And(claim, end < n),
            ops.And(end == hit+1, end-base >= CHUNK, hit < n))
    p.prove("the tail ends exactly at the input length", ops.And(active, n-base <= CHUNK), end == n)
    prior, position = ops.Ints("prior_end position")
    p.prove("a later worker cannot claim an earlier byte",
            ops.And(claim, 0 <= prior, prior <= base, base <= position, position < end),
            ops.And(prior <= position, position < n))

    first, request, cores = ops.Ints("first request cores")
    enough = ops.And(0 < first, first <= n, n <= maximum, 0 <= request, request <= maximum)
    possible = ops.If(first == n, 1, 2+(n-first-1)/CHUNK)
    p.prove("the worker estimate fits usize", enough, ops.And(1 <= possible, possible <= maximum))
    count = jobs(ops, request, cores, possible)
    p.prove("the caller participates and the thread table fits", enough,
            ops.And(1 <= count, count <= WORKERS, count <= possible))
    launched = ops.Int("launched")
    p.prove("every thread start has a free handle", ops.And(enough, 0 <= launched, launched+1 < count),
            ops.And(launched < WORKERS-1, launched+1 < maximum))

    # The mutex serializes claims and publications. The invariant is a
    # published prefix followed by disjoint claimed intervals, then a tail.
    turn, next_start, waiting = ops.Ints("turn next_start waiting")
    state = ops.And(claim, 0 <= turn, turn <= base, end <= next_start, next_start <= n)
    allowed = ops.And(state, publish(turn, base))
    p.prove("only the next contiguous interval can publish", state,
            publish(turn, base) == (turn == base))
    p.prove("publication advances the prefix exactly once", allowed,
            ops.And(turn < end, end <= next_start, ops.Not(publish(end, base))))
    p.prove("the waiting counter cannot wrap",
            ops.And(enough, 0 <= waiting, waiting < count), waiting+1 <= maximum)
    total, contribution = ops.Ints("total contribution")
    bounded = ops.And(allowed, 0 <= total, total <= turn, 0 <= contribution, contribution <= end-base)
    p.prove("bounded contributions have no partial sum overflow", bounded,
            ops.And(0 <= total+contribution, total+contribution <= end, total+contribution <= maximum))
    p.prove("length contributions give the exact prefix length",
            ops.And(bounded, total == turn, contribution == end-base), total+contribution == end)
    amount, hit_cell = ops.Int("amount"), ops.Bool("hit_cell")
    after = amount + ops.If(hit_cell, 1, 0)
    p.prove("one more byte changes its count by zero or one",
            ops.And(0 <= amount, amount <= base, active),
            ops.And(amount <= after, after <= amount+1, after <= n, after <= maximum))
    at_start, at_end, initial = ops.Ints("at_start at_end initial")
    p.prove("byte counts telescope over adjacent intervals",
            ops.And(bounded, total == at_start-initial, contribution == at_end-at_start),
            total+contribution == at_end-initial)
    index = ops.Int("index")
    p.prove("ordered copies cover every output index once", ops.And(allowed, 0 <= index, index < end),
            (index < turn) != ops.And(0 <= index-base, index-base < end-base))
    cap, used, extra = ops.Ints("cap used extra")
    room = ops.And(0 <= used, 0 <= extra, used+extra <= (1 << (bits-2)))
    p.prove("worker output length fits usize", room, used+extra <= maximum)
    p.prove("doubling a smaller output buffer is safe", ops.And(room, 0 < cap, cap < used+extra),
            ops.And(cap < cap*2, cap*2 <= maximum//2))
    return p.goals


def check(bits, evidence=None):
    if source_digest() != MODEL:
        raise ValueError("review changed chunk helpers and their model")
    return {"runtime_helpers_sha256": MODEL, "checks": len(check_width(bits, evidence)),
            "chunk_bytes": CHUNK, "worker_limit": WORKERS}


if __name__ == "__main__":
    print(json.dumps({bits: check(bits) for bits in (32, 64)}, indent=2))
