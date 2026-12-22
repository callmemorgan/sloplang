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

import z3

if __package__:
    from .prove_range import OPTIONS, Proof
else:
    from prove_range import OPTIONS, Proof

# Verified builds use this protocol without importing the compiler lab.
RELATIONS = {"<": operator.lt, "<=": operator.le, ">": operator.gt,
             ">=": operator.ge, "==": operator.eq, "!=": operator.ne}


ROOT = Path(__file__).resolve().parents[1]
MODEL = "b77efd302dbfa910009791199e92146d8dc787edcf51a0c93679878d05affe55"
RUNTIME = "8feb9b2eb62fa3d1a06832d4aa0cbceac6cf03ee8247f6cb9f52a849b0ba6387"
CMP = r"(==|!=|<=|>=|<|>)"


def read_sources():
    return "\n".join((ROOT / name).read_text() for name in (
        "bootstrap/workers.h", "std/workers.slop", "examples/worker_filter.slop"))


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


def check_width(f, bits):
    p = Proof("QF_LIA")
    maximum = 2**bits - 1
    slots, issued, next_id, drafts = z3.Ints("slots issued next drafts")
    limit = z3.And(slots > 0, slots <= 32)

    # All pending numbers lie in [next_id, issued). A draft reserves one
    # previously idle slot. Dead workers can reduce available capacity.
    def queue(lo, hi, owners):
        return z3.And(limit, 0 <= lo, lo <= hi, hi <= maximum - 2,
                      0 <= owners, hi - lo + owners <= slots)

    inv = queue(next_id, issued, drafts)
    p.prove("empty team queue", limit, queue(0, 0, 0))
    p.prove("reserve within the slot bound", z3.And(inv, issued-next_id+drafts < slots),
            queue(next_id, issued, drafts+1))
    p.prove("abandoning a draft releases a slot", z3.And(inv, drafts > 0),
            queue(next_id, issued, drafts-1))
    token, stamp = z3.Ints("token stamp")
    p.prove("an old ticket cannot name a new batch", z3.And(1 <= token, token < stamp, stamp <= maximum),
            z3.Not(f["ticket"](stamp, token)))
    p.prove("a live ticket names its own batch", z3.And(1 <= token, token <= maximum),
            f["ticket"](token, token))
    send = z3.And(inv, drafts > 0, issued < maximum - int(f["margin"]))
    p.prove("admission excludes each reserved error number", send, issued < maximum-2)
    p.prove("admission converts one draft into one pending job", send,
            z3.And(queue(next_id, issued+1, drafts-1), issued >= next_id))

    number = z3.Int("number")
    pending = z3.And(inv, next_id <= number, number < issued)
    p.prove("only the oldest pending number can retire", pending,
            z3.Not(f["skip"](number, next_id)) == (number == next_id))
    after = next_id + (1 if f["advance"] == "++" else -1)
    retire = z3.And(pending, z3.Not(f["skip"](number, next_id)))
    p.prove("any receipt advances once and excludes reissue", retire,
            z3.And(queue(after, issued, drafts), after == number+1, number < after))
    p.prove("each later number remains pending", z3.And(pending, number > next_id),
            z3.And(after <= number, number < issued))

    published, packet_ack, has_marks, succeeded = z3.Bools("published ack filter success")
    packet = z3.Int("packet")
    p.prove("only a matching publication is accepted",
            z3.And(inv, next_id < issued, packet >= 0, packet <= maximum),
            f["publish"](packet, next_id) == (packet == next_id))
    # With the reviewed C precedence, replacing && by || permits a
    # publication without the one-byte acknowledgement, or vice versa.
    confirmed = (z3.And if f["ack"] == "&&" else z3.Or)(published, packet_ack)
    p.prove("confirmation requires publication and acknowledgement", True,
            confirmed == z3.And(published, packet_ack))
    code = z3.If(confirmed, 1, z3.If(published, 2, 3))
    p.prove("lost acknowledgement preserves an uncertain publication",
            z3.And(published, z3.Not(packet_ack)), code == 2)
    p.prove("no publication gives an unknown outcome", z3.Not(published), code == 3)
    expose = (z3.And(confirmed, has_marks, succeeded) if f["select"] == "&&"
              else z3.Or(confirmed, z3.And(has_marks, succeeded)))
    p.prove("only confirmed selections reach the caller", True,
            expose == z3.And(code == 1, has_marks, succeeded))

    width, count, index = z3.Ints("width count index")
    valid = z3.And(1 <= width, width <= (maximum//2)//(bits//4), 0 <= count, count <= width)
    p.prove("append guard exactly covers unused rows", valid,
            f["full"](count, width) == (count == width))
    p.prove("every selection bit fits its mapped array", z3.And(valid, 0 <= index, index < count),
            z3.And(width+7 <= maximum, 0 <= index/8, index/8 < (width+7)/8,
                   0 <= index%8, index%8 < 8))
    if "overflow" not in f:
        return p.goals  # The last two goals belong to the list consumer.
    first, total, value = z3.Ints("first total value")
    p.prove("a local index identifies the original row",
            z3.And(valid, 0 <= index, index < count, 0 <= first, first+count <= maximum),
            z3.And(first <= first+index, first+index < first+count))
    p.prove("selected duration is rejected exactly on overflow",
            z3.And(0 <= total, total <= maximum, 0 <= value, value <= maximum),
            f["overflow"](value, maximum-total) == (total+value > maximum))
    return p.goals


def verify(source=None):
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
    try:
        print(json.dumps(verify(), indent=2))
    except (OSError, ValueError, z3.Z3Exception) as error:
        print(json.dumps({"error": str(error)}), file=sys.stderr)
        sys.exit(1)
