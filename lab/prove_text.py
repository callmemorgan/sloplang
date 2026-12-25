"""Check UTF-8 recognition, scalar counts and byte ranges on validated Text."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys

import z3

from bootstrap.sources import compiler_path
from lab import utf8_flow
from lab.emitted import Captures
from lab.prove_range import OPTIONS, Proof
from lab.prove_scan import RELATIONS


ROOT = Path(__file__).resolve().parents[1]
ENTRY = ROOT / "examples/text.slop"
RUNTIME = ROOT / "bootstrap/runtime.h"
# The two branches of slice differ only in the address of an empty slice, and
# this model has no addresses.
MODEL = "8ce10e4f347870cd26445c96231730c4b513ac868a38264edb67f481052693e4"


def generate(compiler, target):
    command = [compiler_path(compiler), "--file", ENTRY, "--std-root", ROOT / "std", "--target", target]
    return subprocess.check_output(command, timeout=15)


def read(unit, runtime):
    r = Captures(unit.decode("ascii") + "\0" + runtime.decode("ascii"))
    r.capture("valid", "return ((v_at", "==|!=", "v_data.len) ?")
    r.capture("low", "return ((v_byte", "<|<=", "((uint8_t){128}))")
    r.capture("high", "|| (v_byte", ">=|>", "((uint8_t){192})));")
    r.capture("end", "return ((v_i", "==|!=", "v_data.len) ||")
    r.capture("inside", "|| ((v_i", "<|>", "v_data.len) &&")
    r.capture("order", "if (v_lo", ">|>=", "v_hi) {")
    r.capture("past", "if (v_hi", ">|>=", "(v_value.f_data).len)")
    r.capture("left", "if ((", "!?", "sl_1_is_boundary(v_value, v_lo)))")
    r.capture("right", "if ((", "!?", "sl_1_is_boundary(v_value, v_hi)))")
    r.capture("count", "for (; v_i ", "<|<=", " stop; ++v_i) {\nif (sl_1_starts_scalar")
    r.capture("increment", "v_total = SL_NEXT_PROVEN(v_total, ((size_t)", "[012]", "));")
    r.capture("block", "while (source.len - i ", ">=|>|<=", " 8) {")
    r.capture("mask", "if (word & UINT64_C(0x", "[a-f0-9]{16}", ")) break;")
    byte = "[a-f0-9]{2}"
    r.capture("first", "if (lead < 0x", byte, " || lead >")
    r.capture("last", " || lead > 0x", byte, ") {")
    r.capture("e0", "lead == 0xe0 ? 0x", byte, " : lead")
    r.capture("f0", "lead == 0xf0 ? 0x", byte, " : 0x80;")
    r.capture("ed", "lead == 0xed ? 0x", byte, " : lead")
    r.capture("f4", "lead == 0xf4 ? 0x", byte, " : 0xbf;")
    r.capture("truncate", "if (i ", "==|!=", " source.len || source.data[i] < lo")
    return r.check("text operations", MODEL)


def scalar(bs, n, width):
    """Independent specification. Decode the payload bits arithmetically,
    require a shortest encoding, and exclude the surrogate interval.
    """
    base = (0, 0, 192, 224, 240)[width]
    top = (0, 127, 223, 239, 247)[width]
    minimum = (0, 0, 128, 2048, 65536)[width]
    code = bs[0]-base
    tests = [n >= width, bs[0] >= base, bs[0] <= top]
    for b in bs[1:width]:
        tests.extend([b >= 128, b < 192])
        code = 64*code + b-128
    return z3.And(*tests, minimum <= code, code <= 0x10ffff,
                  z3.Or(code < 0xd800, code > 0xdfff))


def check_encoding(f):
    vector = Proof("QF_BV")
    word = z3.BitVec("word", 64)
    ascii_word = z3.And(*(z3.Extract(i, i, word) == 0 for i in range(7, 64, 8)))
    vector.prove("the word shortcut consumes only ASCII and recognizes all ASCII words", True,
                 (word & int(f["mask"], 16) == 0) == ascii_word)
    p = Proof("QF_LIA")
    bs = z3.Ints("lead b1 b2 b3")
    b = bs[0]
    n = z3.Int("remaining")
    domain = z3.And(n > 0, *(z3.And(x >= 0, x <= 255) for x in bs))
    value = {k: int(f[k], 16) for k in ("first", "last", "e0", "ed", "f0", "f4")}
    low = z3.If(b == 0xe0, value["e0"], z3.If(b == 0xf0, value["f0"], 128))
    high = z3.If(b == 0xed, value["ed"], z3.If(b == 0xf4, value["f4"], 191))
    width = z3.If(b < 0xe0, 2, z3.If(b < 0xf0, 3, 4))
    active = z3.And(b >= 128, b >= value["first"], b <= value["last"])
    # Unroll only the at-most-three continuation bytes of one scalar.
    for j in (1, 2, 3):
        attempt = z3.And(active, j < width)
        read_byte = z3.Not(RELATIONS[f["truncate"]](j, n))
        p.prove(f"continuation {j} is read only within the remaining input", z3.And(domain, attempt),
                read_byte == (j < n))
        accepted = z3.And(read_byte, low <= bs[j], bs[j] <= high)
        active = z3.And(active, z3.Or(width <= j, accepted))
        low, high = 128, 191
    step = z3.If(b < 128, 1, z3.If(active, width, 0))
    for size in (1, 2, 3, 4):
        p.prove(f"exactly the canonical {size}-byte scalar prefixes", domain,
                (step == size) == scalar(bs, n, size))
    p.prove("a rejected sequence starts at the first unconsumed byte", domain,
            (step == 0) == z3.Not(z3.Or(*(scalar(bs, n, w) for w in range(1, 5)))))
    p.prove("every accepted scalar makes bounded progress", z3.And(domain, step > 0),
            z3.And(step <= n, step <= 4, 0 <= n-step, n-step < n))
    start = z3.Or(RELATIONS[f["low"]](b, 128), RELATIONS[f["high"]](b, 192))
    p.prove("continuation bytes are exactly those with high bits 10", domain, start == (b/64 != 2))
    return vector.goals + p.goals

def check_width(f, bits):
    p = Proof("QF_LIA")
    limit = 2**bits-1
    length, i, at = z3.Ints("length i at")
    size = z3.And(0 <= length, length <= limit//2)
    pos = z3.And(size, 0 <= i, i <= length)
    block = RELATIONS[f["block"]](length-i, 8)
    p.prove("the word read fits and advances the validated prefix", z3.And(pos, block),
            z3.And(i+8 <= length, i+8 <= limit, length-(i+8) < length-i))
    p.prove("text construction requires a completely valid prefix", z3.And(size, 0 <= at, at <= length),
            RELATIONS[f["valid"]](at, length) == (at == length))

    def boundary(offset, lead):
        return z3.Or(RELATIONS[f["end"]](offset, length),
                     z3.And(RELATIONS[f["inside"]](offset, length), lead))

    word = z3.And(size, 0 <= i, i <= limit)
    access = z3.And(z3.Not(RELATIONS[f["end"]](i, length)), RELATIONS[f["inside"]](i, length))
    p.prove("short circuit guards every unchecked boundary read", word, access == (i < length))
    lead = z3.Bool("scalar_start")
    p.prove("the end and every scalar start are boundaries", word,
            boundary(i, lead) == z3.Or(i == length, z3.And(i < length, lead)))

    lo, hi = z3.Ints("lo hi")
    left, right = z3.Bools("left_start right_start")
    bounds = z3.And(size, 0 <= lo, lo <= limit, 0 <= hi, hi <= limit)
    # The lead facts summarize the byte at each endpoint when present.
    # Treating them independently even at equal offsets overapproximates
    # actual inputs and forces both guards to hold.
    rev = RELATIONS[f["order"]](lo, hi)
    past = RELATIONS[f["past"]](hi, length)
    bad_left = boundary(lo, left) != (f["left"] == "!")
    bad_right = boundary(hi, right) != (f["right"] == "!")
    outcome = z3.If(rev, 1, z3.If(past, 2, z3.If(bad_left, 3, z3.If(bad_right, 4, 0))))
    p.prove("reversed endpoints are rejected first", bounds, (outcome == 1) == (lo > hi))
    p.prove("past the end takes precedence over split scalars", bounds,
            (outcome == 2) == z3.And(lo <= hi, hi > length))
    within = z3.And(bounds, lo <= hi, hi <= length)
    split_lo, split_hi = z3.And(lo < length, z3.Not(left)), z3.And(hi < length, z3.Not(right))
    p.prove("report the first split endpoint", within,
            z3.And((outcome == 3) == split_lo, (outcome == 4) == z3.And(z3.Not(split_lo), split_hi)))
    p.prove("each accepted interval contains only complete scalars", bounds,
            (outcome == 0) == z3.And(lo <= hi, hi <= length, z3.Not(split_lo), z3.Not(split_hi)))
    off = z3.Int("view_offset")
    p.prove("a slice stays inside the same backing bytes", z3.And(bounds, outcome == 0, 0 <= off, off < hi-lo),
            z3.And(0 <= lo+off, lo+off < hi, lo+off < length, hi-lo <= length))

    # Induct on the count of non-continuation bytes in the prefix.
    count, exact = z3.Ints("count exact")

    def invariant(index, seen, expected):
        return z3.And(size, 0 <= index, index <= length, 0 <= seen, seen <= index, seen == expected)

    p.prove("the empty prefix has zero scalars", size, invariant(0, 0, 0))
    head = invariant(i, count, exact)
    more = RELATIONS[f["count"]](i, length)
    p.prove("the scalar count loop reads a live byte", z3.And(head, more), i < length)
    updated = count + z3.If(lead, int(f["increment"]), 0)
    p.prove("each scalar start contributes exactly one", z3.And(head, more),
            z3.And(invariant(i+1, updated, exact+z3.If(lead, 1, 0)), updated <= limit, i+1 <= limit))
    p.prove("the final count covers the whole input", z3.And(head, z3.Not(more)),
            z3.And(i == length, count == exact))
    return p.goals


def verify(compiler=None):
    runtime = RUNTIME.read_bytes()
    native = generate(compiler, "native")
    wasm = generate(compiler, "wasm32-wasi")
    if wasm != b"#define SLOP_WASM_TARGET 1\n" + native:
        raise ValueError("review divergent WebAssembly text operations")
    facts = read(native, runtime)
    encoding = check_encoding(facts)
    incremental = utf8_flow.verify(compiler, facts)
    widths = {bits: check_width(facts, bits) for bits in (32, 64)}
    if RUNTIME.read_bytes() != runtime:
        raise ValueError("runtime changed during text proof")
    return {
        "proved": "UTF-8 step, scalar counting and slicing of validated text",
        "encoding": encoding, "checks": widths, "incremental": incremental,
        "native_c_sha256": sha256(native).hexdigest(), "wasi_c_sha256": sha256(wasm).hexdigest(),
        "runtime_sha256": sha256(runtime).hexdigest(),
        "solver": {"z3": z3.get_version_string(), "logic": "QF_BV and QF_LIA", **OPTIONS},
        "requires": ["valid immutable byte storage no larger than PTRDIFF_MAX", "Text constructed by std.text"],
        "assumes": ["the reviewed translation, loop invariants, runtime helpers, C semantics and Z3"],
        "unproved": ["compiler correctness, storage lifetimes, grapheme boundaries and normalization"],
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--compiler")
    try:
        print(json.dumps(verify(parser.parse_args().compiler), indent=2))
    except (OSError, ValueError, subprocess.SubprocessError, z3.Z3Exception) as error:
        print(json.dumps({"error": str(error)}), file=sys.stderr)
        sys.exit(1)
