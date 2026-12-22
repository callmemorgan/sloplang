"""Safety of the reviewed delimiter partition and in-order publication model."""

from hashlib import sha256
from pathlib import Path
import json

import z3

if __package__:
    from .prove_range import Proof
else:
    from prove_range import Proof


CHUNK = 256 * 1024
WORKERS = 32
ROOT = Path(__file__).resolve().parents[1]
MODEL = "a8252358553579fe40ed027107e66741b74f55c50a6860c5f49cdbd18aaf4f92"


def source_digest():
    fingerprint = sha256()
    for path in ("compiler/parallel.slop", "compiler/effects.slop", "bootstrap/chunks.h",
                 "bootstrap/byte_search.h"):
        fingerprint.update((ROOT / path).read_bytes().replace(b"\r\n", b"\n"))
    runtime = (ROOT / "bootstrap/runtime.h").read_bytes().replace(b"\r\n", b"\n")
    start = runtime.index(b"#define SLOP_OUTPUT_GROUPS")
    fingerprint.update(runtime[start:runtime.index(b"static inline void sl_write_byte(", start)])
    return fingerprint.hexdigest()


def boundary(n, base, hit):
    return z3.If(n-base <= CHUNK, n, z3.If(hit < n, hit+1, n))


def publish(turn, first):
    return turn == first


def jobs(request, cores, possible):
    automatic = z3.If(cores <= 0, 1, z3.If(cores > 8, 8, cores))
    chosen = z3.If(request == 0, automatic, request)
    capped = z3.If(chosen > WORKERS, WORKERS, chosen)
    return z3.If(capped > possible, possible, capped)


def check_width(bits):
    p = Proof("QF_LIA")
    maximum = (1 << bits)-1
    n, base, hit = z3.Ints("size base hit")
    active = z3.And(0 <= base, base < n, n <= maximum)
    search = base + CHUNK - 1
    scan = z3.And(active, n-base > CHUNK)
    p.prove("the delimiter search begins inside the input", scan,
            z3.And(base <= search, search < n, search <= maximum))
    # find_byte returns its first hit or the end. The exact choice of hit
    # is immaterial to the partition, apart from the delimiter at a hit.
    claim = z3.And(active, z3.Implies(n-base > CHUNK, z3.And(search <= hit, hit <= n)))
    end = boundary(n, base, hit)
    p.prove("each claim consumes a nonempty in-bounds interval", claim, z3.And(base < end, end <= n))
    p.prove("claiming the next interval makes progress", claim,
            z3.And(n-end >= 0, n-end < n-base))
    p.prove("an interior boundary includes the delimiter", z3.And(claim, end < n),
            z3.And(end == hit+1, end-base >= CHUNK, hit < n))
    p.prove("the tail ends exactly at the input length", z3.And(active, n-base <= CHUNK), end == n)
    prior, position = z3.Ints("prior_end position")
    p.prove("a later worker cannot claim an earlier byte",
            z3.And(claim, 0 <= prior, prior <= base, base <= position, position < end),
            z3.And(prior <= position, position < n))

    first, request, cores = z3.Ints("first request cores")
    enough = z3.And(0 < first, first <= n, n <= maximum, 0 <= request, request <= maximum)
    possible = z3.If(first == n, 1, 2+(n-first-1)/CHUNK)
    p.prove("the worker estimate fits usize", enough, z3.And(1 <= possible, possible <= maximum))
    count = jobs(request, cores, possible)
    p.prove("the caller participates and the thread table fits", enough,
            z3.And(1 <= count, count <= WORKERS, count <= possible))
    launched = z3.Int("launched")
    p.prove("every thread start has a free handle", z3.And(enough, 0 <= launched, launched+1 < count),
            z3.And(launched < WORKERS-1, launched+1 < maximum))

    # The mutex serializes claims and publications. The invariant is a
    # published prefix followed by disjoint claimed intervals, then a tail.
    turn, next_start, waiting = z3.Ints("turn next_start waiting")
    state = z3.And(claim, 0 <= turn, turn <= base, end <= next_start, next_start <= n)
    allowed = z3.And(state, publish(turn, base))
    p.prove("only the next contiguous interval can publish", state,
            publish(turn, base) == (turn == base))
    p.prove("publication advances the prefix exactly once", allowed,
            z3.And(turn < end, end <= next_start, z3.Not(publish(end, base))))
    p.prove("the waiting counter cannot wrap",
            z3.And(enough, 0 <= waiting, waiting < count), waiting+1 <= maximum)
    total, contribution = z3.Ints("total contribution")
    bounded = z3.And(allowed, 0 <= total, total <= turn, 0 <= contribution, contribution <= end-base)
    p.prove("bounded contributions have no partial sum overflow", bounded,
            z3.And(0 <= total+contribution, total+contribution <= end, total+contribution <= maximum))
    p.prove("length contributions give the exact prefix length",
            z3.And(bounded, total == turn, contribution == end-base), total+contribution == end)
    amount, hit_cell = z3.Int("amount"), z3.Bool("hit_cell")
    after = amount + z3.If(hit_cell, 1, 0)
    p.prove("one more byte changes its count by zero or one",
            z3.And(0 <= amount, amount <= base, active),
            z3.And(amount <= after, after <= amount+1, after <= n, after <= maximum))
    at_start, at_end, initial = z3.Ints("at_start at_end initial")
    p.prove("byte counts telescope over adjacent intervals",
            z3.And(bounded, total == at_start-initial, contribution == at_end-at_start),
            total+contribution == at_end-initial)
    index = z3.Int("index")
    p.prove("ordered copies cover every output index once", z3.And(allowed, 0 <= index, index < end),
            z3.Xor(index < turn, z3.And(0 <= index-base, index-base < end-base)))
    cap, used, extra = z3.Ints("cap used extra")
    room = z3.And(0 <= used, 0 <= extra, used+extra <= (1 << (bits-2)))
    p.prove("worker output length fits usize", room, used+extra <= maximum)
    p.prove("doubling a smaller output buffer is safe", z3.And(room, 0 < cap, cap < used+extra),
            z3.And(cap < cap*2, cap*2 <= maximum//2))
    return p.goals


def check(bits):
    if source_digest() != MODEL:
        raise ValueError("review changed chunk helpers and their model")
    return {"runtime_helpers_sha256": MODEL, "checks": len(check_width(bits)),
            "chunk_bytes": CHUNK, "worker_limit": WORKERS}


if __name__ == "__main__":
    print(json.dumps({bits: check(bits) for bits in (32, 64)}, indent=2))
