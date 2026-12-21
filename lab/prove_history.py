"""Check the search and version bookkeeping model for std.history.

Read the comparisons and count changes from the actual source. Pin the
remaining code to the reviewed hand translation. In particular, changing
the loop shape, index expressions or page size needs a fresh review.
"""

from hashlib import sha256
import json
from pathlib import Path
import re
import sys

import z3

from lab.prove_range import OPTIONS, Proof
from lab.prove_scan import RELATIONS, reviewed_section


ROOT = Path(__file__).resolve().parents[1]
MODEL = "cd9d1f35995df86d8fe7b321dc9ddbf661cb57e6acddbb86ff8d10dec89fd037"
CMP = r"(==|!=|<=|>=|<|>)"


def read_sources():
    def read(path):
        return (ROOT / path).read_bytes().replace(b"\r\n", b"\n")

    stamp = reviewed_section(read("bootstrap/system.h"), b"static inline size_t sl_0N_history_stamp(")
    return (read("std/history.slop") + stamp).decode()


def extract(source):
    facts = {}

    def capture(name, before, after, pattern=CMP):
        nonlocal source
        expr = re.escape(before) + pattern + re.escape(after)
        found = re.findall(expr, source)
        if len(found) != 1:
            raise ValueError(f"review changed history expression for {name}")
        facts[name] = RELATIONS[found[0]] if pattern == CMP else int(found[0])
        source = re.sub(expr, before + "{" + name + "}" + after, source)

    capture("rank", "needle", "p.past")
    capture("key", "needle", "p.high")
    capture("row", "h.pages[page][mid].key", "key")
    capture("increment", "h.refs.set(page,users", ")", r"([+-][0-9]+)")
    capture("decrement", "let left=h.refs[page]", "\n", r"([+-][0-9]+)")
    capture("recycle", "if left", "0 {")
    capture("active", "h.roots[v.slot].revision", "v.revision")
    capture("full", "return last ", " SIZE_MAX ?")
    digest = sha256(source.encode()).hexdigest()
    if digest != MODEL:
        raise ValueError(f"review changed history implementation and model ({digest})")
    return facts


def searches(p, f, maximum):
    # The sorted input has a mathematical boundary cut in [0,n]. For an
    # arbitrary probe the specification tells us which side it belongs on.
    n, cut, lo, hi, x, pivot = z3.Ints("n cut lo hi needle pivot")
    ordered = z3.And(0 <= cut, cut <= n, n <= maximum)

    def invariant(left, right):
        return z3.And(0 <= left, left <= cut, cut <= right, right <= n)

    p.prove("initial search interval", ordered, invariant(0, n))
    mid = lo + (hi - lo) / 2
    live = z3.And(ordered, invariant(lo, hi), lo < hi)
    p.prove("midpoint and successor fit", live,
            z3.And(lo <= mid, mid < hi, mid + 1 <= maximum))
    # A page high key is inclusive. Its ending rank is exclusive.
    for kind, before, advance in [
        ("key", pivot < x, f["key"](x, pivot)),
        ("rank", pivot <= x, f["rank"](x, pivot)),
        ("row", pivot < x, f["row"](pivot, x)),
    ]:
        step = z3.And(live, 0 <= x, x <= maximum, 0 <= pivot, pivot <= maximum,
                      (mid < cut) == before)
        left, right = z3.If(advance, mid + 1, lo), z3.If(advance, hi, mid)
        p.prove(f"{kind} search preserves the boundary and shortens the interval", step,
                z3.And(invariant(left, right), right - left < hi - lo))
    p.prove("exit gives the first qualifying index or end",
            z3.And(ordered, invariant(lo, hi), lo >= hi), lo == cut)

    # Instantiate the boundary property at the final element. In the
    # selected page, locate must be safe even if the key is absent.
    nonempty = z3.And(ordered, n > 0, 0 <= x, x <= maximum, pivot <= maximum)
    p.prove("a selected high key rules out a past-end row",
            z3.And(nonempty, x <= pivot, (n - 1 < cut) == (pivot < x)), cut < n)
    p.prove("a valid rank selects an existing part",
            z3.And(nonempty, x < pivot, (n - 1 < cut) == (pivot <= x)), cut < n)
    start, length, past = z3.Ints("start length past")
    page = z3.And(0 <= start, 1 <= length, length <= 128, past == start + length,
                  past <= maximum)
    p.prove("rank maps into a partial page", z3.And(page, start <= x, x < past),
            z3.And(past >= length, x - (past - length) >= 0, x - (past - length) < length))


def ownership(p, f, maximum):
    # Count direct directory entries for one arbitrary page. A successful
    # link consumes one available stamp's worth of headroom, even when
    # many other pages also gain a reference to the new directory.
    refs, roots, last = z3.Ints("refs roots last")
    invariant = z3.And(0 <= refs, refs <= roots, roots <= last, last <= maximum)
    p.prove("a fresh page starts without readers", z3.And(invariant, roots == 0), refs == 0)
    linked = refs + f["increment"]
    p.prove("link adds exactly one reference within range", z3.And(invariant, last < maximum),
            z3.And(linked == refs + 1, 1 <= linked, linked <= roots + 1, linked <= maximum))
    others = z3.Int("other_directories")
    releasing = z3.And(invariant, others >= 0, refs == others + 1)
    left = refs + f["decrement"]
    p.prove("release preserves every other reference", releasing,
            z3.And(left == others, 0 <= left, left <= roots - 1))
    p.prove("only the final reference recycles a page", releasing,
            f["recycle"](left, 0) == (others == 0))
    p.prove("releasing a different directory leaves room for all readers",
            z3.And(invariant, refs < roots), refs <= roots - 1)

    # The runtime issues nonzero stamps serially. Released slots are
    # marked zero. A client cannot construct its own Version.
    stamp = z3.If(f["full"](last, maximum), 0, last + 1)
    old = z3.Int("issued")
    p.prove("fresh stamps strictly increase", z3.And(0 <= last, last < maximum),
            z3.And(stamp == last + 1, 1 <= stamp, stamp <= maximum))
    p.prove("exhaustion does not wrap", last == maximum, stamp == 0)
    issued = z3.And(1 <= old, old <= last, last <= maximum)
    p.prove("released slots reject all issued stamps", issued, z3.Not(f["active"](0, old)))
    p.prove("a reused slot rejects earlier and foreign stamps", z3.And(issued, last < maximum),
            z3.Not(f["active"](stamp, old)))
    p.prove("the matching live stamp is accepted", issued, f["active"](old, old))


def verify(source=None):
    facts = extract(read_sources() if source is None else source)
    checks = {}
    for bits in (32, 64):
        p = Proof("QF_LIA")
        searches(p, facts, 2**bits - 1)
        ownership(p, facts, 2**bits - 1)
        checks[bits] = p.goals
    return {
        "proved": "history search and reference count arithmetic",
        "reviewed_context": MODEL, "checks": checks,
        "solver": {"z3": z3.get_version_string(), "logic": "QF_LIA", **OPTIONS},
        "assumes": ["sorted nonempty pages and exact high keys and ending ranks",
                    "one link per page per directory and one release per live entry",
                    "one stamp source with serialized publication, private fields and valid vector operations",
                    "the reviewed hand translation and Z3"],
        "unproved": ["construction of the directories and sorted pages, callback behavior and allocation",
                     "the compilers, C runtime, destructors and general memory safety"],
    }


if __name__ == "__main__":
    try:
        print(json.dumps(verify(), indent=2))
    except (OSError, ValueError, z3.Z3Exception) as error:
        print(json.dumps({"error": str(error)}), file=sys.stderr)
        sys.exit(1)
