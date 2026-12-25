"""Check a source-pinned model of the ordered worker protocol and bounds.

The dispatcher owns the queue counters. A worker cannot write them.
A lost reply advances the queue by one uncertain result, never by retrying
a submission. This is a safety argument, with no scheduling assumption.
"""

from hashlib import sha256
import json
import operator
from pathlib import Path
import re
import sys

if __package__:
    from .runtime_proof import model
else:
    from runtime_proof import model

# Verified builds use this protocol without importing the compiler lab.
RELATIONS = {"<": operator.lt, "<=": operator.le, ">": operator.gt,
             ">=": operator.ge, "==": operator.eq, "!=": operator.ne}


ROOT = Path(__file__).resolve().parents[1]
MODEL = "8c4d485f2c5ff58bd664685bfa32c721271ce37b19f71b54ed168bf84ed19840"
RUNTIME = "cf8ab9912d808e3160039e2a048376e9259da257c54c3c8745e7b31ffb9c3af5"
CMP = r"(==|!=|<=|>=|<|>)"
LIMIT = 32


def check_limit():
    """The runtime refuses more workers than the models allow for."""
    if f"\n#define SLOP_JOB_LIMIT {LIMIT}\n" not in (ROOT / "bootstrap/process.h").read_text():
        raise ValueError("review changed worker limit and protocol model")


def read_sources():
    return "\n".join((ROOT / name).read_text() for name in (
        "bootstrap/workers.h", "bootstrap/descriptors.h", "std/workers.slop", "examples/worker_filter.slop"))


def extract(source, *, runtime_only=False):
    facts = {}

    def capture(name, left, right, pattern=CMP):
        nonlocal source
        expr = re.escape(left) + pattern + re.escape(right)
        found = re.findall(expr, source)
        if len(found) != 1:
            raise ValueError(f"review worker operation {name}")
        facts[name] = RELATIONS[found[0]] if pattern == CMP else found[0]
        source = re.sub(expr, lambda _: left + "{" + name + "}" + right, source)

    capture("ticket", "return s->ticket ", " stamp ? s : NULL")
    capture("full", "s->task.count ", " slop_crew->rows) return false")
    capture("margin", "issued >= SIZE_MAX - ", ") return SIZE_MAX - 2;", r"([0-9])")
    capture("skip", "p->slots[index].task.number ", " p->next")
    capture("publish", "packet.number ", " p->next")
    capture("ack", "confirmed = s->published ", " n == 1", r"(&&|\|\|)")
    capture("select", "p->selected = confirmed ", " s->marks", r"(&&|\|\|)")
    capture("advance", "s->pending = false;\n    ", "p->next;", r"(\+\+|--)")
    if not runtime_only:
        capture("overflow", "if n", "usize_max()-total")
    digest = sha256(source.encode()).hexdigest()
    if digest != (RUNTIME if runtime_only else MODEL):
        raise ValueError(f"review changed workers and protocol model ({digest})")
    return facts


def check_width(f, bits, evidence=None):
    ops, p = model("workers", "QF_LIA", evidence)
    maximum = 2**bits - 1
    slots, issued, next_id, drafts = ops.Ints("slots issued next drafts")
    limit = ops.And(slots > 0, slots <= LIMIT)

    # All pending numbers lie in [next_id, issued). A draft reserves one
    # previously idle slot. Dead workers can reduce available capacity.
    def queue(lo, hi, owners):
        return ops.And(limit, 0 <= lo, lo <= hi, hi <= maximum - 2,
                      0 <= owners, hi - lo + owners <= slots)

    inv = queue(next_id, issued, drafts)
    p.prove("empty team queue", limit, queue(0, 0, 0))
    p.prove("reserve within the slot bound", ops.And(inv, issued-next_id+drafts < slots),
            queue(next_id, issued, drafts+1))
    p.prove("abandoning a draft releases a slot", ops.And(inv, drafts > 0),
            queue(next_id, issued, drafts-1))
    token, stamp = ops.Ints("token stamp")
    p.prove("an old ticket cannot name a new batch", ops.And(1 <= token, token < stamp, stamp <= maximum),
            ops.Not(f["ticket"](stamp, token)))
    p.prove("a live ticket names its own batch", ops.And(1 <= token, token <= maximum),
            f["ticket"](token, token))
    send = ops.And(inv, drafts > 0, issued < maximum - int(f["margin"]))
    p.prove("admission excludes each reserved error number", send, issued < maximum-2)
    p.prove("admission converts one draft into one pending job", send,
            ops.And(queue(next_id, issued+1, drafts-1), issued >= next_id))

    number = ops.Int("number")
    pending = ops.And(inv, next_id <= number, number < issued)
    p.prove("only the oldest pending number can retire", pending,
            ops.Not(f["skip"](number, next_id)) == (number == next_id))
    after = next_id + (1 if f["advance"] == "++" else -1)
    retire = ops.And(pending, ops.Not(f["skip"](number, next_id)))
    p.prove("any receipt advances once and excludes reissue", retire,
            ops.And(queue(after, issued, drafts), after == number+1, number < after))
    p.prove("each later number remains pending", ops.And(pending, number > next_id),
            ops.And(after <= number, number < issued))

    published, packet_ack, has_marks, succeeded = ops.Bools("published ack filter success")
    packet = ops.Int("packet")
    p.prove("only a matching publication is accepted",
            ops.And(inv, next_id < issued, packet >= 0, packet <= maximum),
            f["publish"](packet, next_id) == (packet == next_id))
    # With the reviewed C precedence, replacing && by || permits a
    # publication without the one-byte acknowledgement, or vice versa.
    confirmed = (ops.And if f["ack"] == "&&" else ops.Or)(published, packet_ack)
    p.prove("confirmation requires publication and acknowledgement", True,
            confirmed == ops.And(published, packet_ack))
    code = ops.If(confirmed, 1, ops.If(published, 2, 3))
    p.prove("lost acknowledgement preserves an uncertain publication",
            ops.And(published, ops.Not(packet_ack)), code == 2)
    p.prove("no publication gives an unknown outcome", ops.Not(published), code == 3)
    expose = (ops.And(confirmed, has_marks, succeeded) if f["select"] == "&&"
              else ops.Or(confirmed, ops.And(has_marks, succeeded)))
    p.prove("only confirmed selections reach the caller", True,
            expose == ops.And(code == 1, has_marks, succeeded))

    width, count, index = ops.Ints("width count index")
    valid = ops.And(1 <= width, width <= (maximum//2)//(bits//4), 0 <= count, count <= width)
    p.prove("append guard exactly covers unused rows", valid,
            f["full"](count, width) == (count == width))
    p.prove("every selection bit fits its mapped array", ops.And(valid, 0 <= index, index < count),
            ops.And(width+7 <= maximum, 0 <= index/8, index/8 < (width+7)/8,
                   0 <= index%8, index%8 < 8))
    if "overflow" not in f:
        return p.goals  # The last two goals belong to the list consumer.
    first, total, value = ops.Ints("first total value")
    p.prove("a local index identifies the original row",
            ops.And(valid, 0 <= index, index < count, 0 <= first, first+count <= maximum),
            ops.And(first <= first+index, first+index < first+count))
    p.prove("selected duration is rejected exactly on overflow",
            ops.And(0 <= total, total <= maximum, 0 <= value, value <= maximum),
            f["overflow"](value, maximum-total) == (total+value > maximum))
    return p.goals


def verify(source=None):
    import z3
    if __package__:
        from .prove_range import OPTIONS
    else:
        from prove_range import OPTIONS

    check_limit()
    facts = extract(read_sources() if source is None else source)
    return {
        "proved": "worker queue, publication and selection safety model",
        "reviewed_context": MODEL, "checks": {bits: check_width(facts, bits) for bits in (32, 64)},
        "solver": {"z3": z3.get_version_string(), "logic": "QF_LIA", **OPTIONS},
        "assumes": ["a serial dispatcher and exclusive ticket transfers with one pending number per slot",
                    "valid mappings and ordered packets on each dedicated control socket",
                    "a worker publishes at most once, acknowledges afterwards and then waits for new work",
                    "the reviewed hand translation, slot transitions, vector cleanup and Z3"],
        "unproved": ["scheduling, liveness, child termination and OS or compiler correctness",
                     "external side effects, crash recovery and general memory safety"],
    }


if __name__ == "__main__":
    import z3
    try:
        print(json.dumps(verify(), indent=2))
    except (OSError, ValueError, z3.Z3Exception) as error:
        print(json.dumps({"error": str(error)}), file=sys.stderr)
        sys.exit(1)
