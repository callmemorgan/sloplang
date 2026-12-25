"""Connect the crew transport's confirmation rule to try_sum_chunks."""

from hashlib import sha256
import json
import re

if __package__:
    from . import prove_workers as crew
    from .runtime_proof import model
else:
    import prove_workers as crew
    from runtime_proof import model


MODEL = "352c753096d980acf76057fde3f1ca564f1975e62ded73ae5973f7706973eff4"


def sources():
    root = crew.ROOT / "bootstrap"
    protocol = "\n".join((root / name).read_text() for name in ("workers.h", "descriptors.h"))
    return protocol, (root / "supervised_chunks.h").read_text()


def digest(protocol, consumer):
    return sha256((protocol + "\0" + consumer).encode()).hexdigest()


def extract(source):
    facts = {}

    def comparison(name, left, right):
        nonlocal source
        pattern = re.escape(left) + crew.CMP + re.escape(right)
        matches = re.findall(pattern, source)
        if len(matches) != 1:
            raise ValueError(f"review the supervisor's {name} guard")
        facts[name] = crew.RELATIONS[matches[0]]
        source = re.sub(pattern, lambda _: left + "{" + name + "}" + right, source)

    comparison("sent", "if (id ", " issued ||")
    comparison("reserved", "|| id ", " SIZE_MAX - 2)")
    comparison("pending", "if (next ", " issued ||")
    comparison("confirmed", "sl_0N_crew_wait(key, 0) ", " 1)")
    comparison("sequence", "sl_0N_crew_field(0) ", " next")
    comparison("slot", "|| slot ", " jobs")
    comparison("pair", "sl_0N_crew_field(2) ", " 2")
    comparison("success", "sl_0N_crew_field(3) ", " 1")
    comparison("progress", "if (end ", " committed ||")
    comparison("claimed", "|| end ", " sent ||")
    comparison("bounded", "|| value ", " end - committed")
    comparison("complete", "bool complete = committed ", " data.len;")
    reviewed = sha256(source.encode()).hexdigest()
    if reviewed != MODEL:
        raise ValueError(f"review changed supervised fold and model ({reviewed})")
    return facts


def check_width(f, bits, evidence=None):
    ops, p = model("receipts", "QF_LIA", evidence)
    maximum = 2**bits-1
    issued, next_id, number, jobs = ops.Ints("issued next number jobs")
    queue = ops.And(0 <= next_id, next_id <= issued, issued <= maximum-2,
                   1 <= jobs, jobs <= crew.LIMIT, issued-next_id <= jobs)
    sent = ops.Not(ops.Or(f["sent"](number, issued), f["reserved"](number, maximum-2)))
    p.prove("accept only the next admitted sequence", ops.And(queue, 0 <= number, number <= maximum),
            sent == ops.And(number == issued, number < maximum-2))
    p.prove("the two offsets and slot table fit on the target", queue,
            ops.And(jobs*2*(bits//4) <= maximum//2, jobs*(bits//8) <= maximum//2))

    code, slot, rows, success = ops.Ints("code slot rows success")
    fields = ops.And(0 <= number, number <= maximum, 0 <= code, code <= 4,
                    0 <= slot, slot <= maximum, 0 <= rows, rows <= maximum, 0 <= success, success <= 1)
    ready = ops.Not(ops.Or(f["pending"](next_id, issued), f["confirmed"](code, 1)))
    p.prove("a pending job needs confirmation", ops.And(queue, fields),
            ready == ops.And(next_id < issued, code == 1))
    # Code 2 carries a real publication. No value in it is authoritative.
    p.prove("lost acknowledgement cannot update the sum",
            ops.And(queue, fields, next_id < issued, code == 2), ops.Not(ready))
    accept = ops.And(ready, ops.Not(ops.Or(f["sequence"](number, next_id), f["slot"](slot, jobs),
                                         f["pair"](rows, 2), f["success"](success, 1))))
    p.prove("the next successful two-offset receipt selects a live slot", ops.And(queue, fields),
            accept == ops.And(ready, number == next_id, slot < jobs, rows == 2, success == 1))
    p.prove("acceptance advances once without reissue", ops.And(queue, fields, accept),
            ops.And(next_id+1 <= issued, next_id+1 > number, next_id+1 < maximum))

    pos, end, filled, size, value, total = ops.Ints("pos end filled size value total")
    state = ops.And(0 <= pos, pos < size, pos <= filled, filled <= size, size <= maximum,
                   0 <= total, total <= pos, 0 <= value, value <= maximum, 0 <= end, end <= maximum)
    take = ops.Not(ops.Or(f["progress"](end, pos), f["claimed"](end, filled), f["bounded"](value, end-pos)))
    p.prove("a receipt covers a nonempty admitted range with a bounded contribution", state,
            take == ops.And(pos < end, end <= filled, value <= end-pos))
    p.prove("commit preserves the prefix sum bound", ops.And(state, take),
            ops.And(total+value <= end, end <= size, total+value <= maximum))
    p.prove("commit shortens the unconfirmed suffix", ops.And(state, take),
            ops.And(0 <= size-end, size-end < size-pos))
    # The empty-input fast path returns zero. A launch failure can only
    # happen on a nonempty input. At all other exits pos is the committed
    # prefix length; only a successful retirement ever advances it.
    final = ops.And(0 <= pos, pos <= size, size <= maximum, 0 <= total, total <= pos)
    complete = f["complete"](pos, size)
    p.prove("only the complete sum is public", final, complete == (pos == size))
    p.prove("a failed fold reports the first unconfirmed offset", ops.And(final, ops.Not(complete)),
            ops.And(pos >= 0, pos < size))
    return p.goals


def check(bits, evidence=None):
    crew.check_limit()
    protocol, consumer = sources()
    guards = crew.extract(protocol, runtime_only=True)
    transport = crew.check_width(guards, bits, evidence)
    fold = check_width(extract(consumer), bits, evidence)
    return {"runtime_helpers_sha256": digest(protocol, consumer), "protocol_checks": len(transport),
            "consumer_checks": len(fold), "success": "all_confirmed", "failure": "first_unconfirmed_offset"}


if __name__ == "__main__":
    print(json.dumps({bits: check(bits) for bits in (32, 64)}, indent=2))
