"""Check the incremental UTF-8 state against the verified contiguous reader."""

from hashlib import sha256
from pathlib import Path
import subprocess

import z3

from bootstrap.sources import compiler_path
from lab.emitted import Captures
from lab.prove_range import Proof
from lab.prove_scan import RELATIONS


ROOT = Path(__file__).resolve().parents[1]
# The native reader remembers the previous sample. Wasm tests for
# another iteration before checking data.len-i at the end of the body.
# Pin both complete translations and compare every extracted choice.
MODEL = "08745b28d61a2caa29415873240ea810d3e20b1f86e9ae946b5e7daf80a9b636"
WASI_MODEL = "44c127657365cfa42da0365f388ddceb5a1d76515572dd9a26535e6591540813"


def extract(compiler, target):
    entry = ROOT / "examples/check_utf8.slop"
    return subprocess.check_output([compiler_path(compiler), "--file", entry, "--std-root", ROOT / "std",
                                    "--target", target], timeout=15)


def read(code, model=MODEL):
    r = Captures(code.decode("ascii"))
    r.capture("sticky", "return (t_9 = v_state.f_failure, (t_9", "==|!=", "((size_t){UINT64_C(0)})))")
    r.capture("full", "if (v_seen", "==|!=", "sl_usize_max())")
    r.capture("limit", "if (v_run", ">|>=", "(t_122 = sl_usize_max()")
    r.capture("mark", "v_start = ", "v_seen|v_i", ";\nif (((v_byte")
    r.capture("first", "if (((v_byte<((size_t)", "[12][0-9]{2}", ")) || (v_byte>")
    r.capture("last", "|| (v_byte>((size_t)", "[12][0-9]{2}", ")))) {")
    for name, value in (("e0", 224), ("f0", 240), ("ed", 237), ("f4", 244)):
        r.capture(name, f"(v_byte==((size_t){value})) ? ((size_t)", "[12][0-9]{2}", ") :")
    r.capture("decrement", "v_left = sub(v_left, ((size_t)", "[012]", "));")
    r.capture("increment", "v_count = add(v_count, ((size_t)", "[012]", "));")
    r.capture("eof", "t_33 = v_state.f_left, (t_33", "==|!=", "((size_t){UINT64_C(0)}))")
    return r.check("incremental UTF-8", model)


def check(f, batch, bits):
    # The pinned code uses the same width thresholds as the contiguous
    # reader. It carries the first continuation interval across calls
    # and resets it to [128,191] after each accepted continuation.
    p = Proof("QF_LIA")
    byte, x = z3.Ints("byte continuation")
    live = z3.And(128 <= byte, byte <= 255, 0 <= x, x <= 255)

    def classify(table, radix):
        def number(k):
            return int(table[k], radix)
        starts = z3.And(byte >= number("first"), byte <= number("last"))
        lo = z3.If(byte == 224, number("e0"), z3.If(byte == 240, number("f0"), 128))
        hi = z3.If(byte == 237, number("ed"), z3.If(byte == 244, number("f4"), 191))
        return starts, z3.And(lo <= x, x <= hi)

    start, follows = classify(f, 10)
    expected, tail = classify(batch, 16)
    p.prove("lead and first continuation agree with whole-input validation", live,
            z3.And(start == expected, z3.Implies(start, follows == tail)))

    limit = 2**bits-1
    seen, total, pos, run = z3.Ints("seen total position run")
    ready = z3.And(0 <= pos, pos <= seen, seen <= limit, 0 <= total, total <= seen)
    p.prove("the next byte fits exactly when the counter has room", ready,
            RELATIONS[f["full"]](seen, limit) == (seen+1 > limit))
    ascii_run = z3.And(ready, seen < limit, 0 < run, run <= limit//2)
    over = RELATIONS[f["limit"]](run, limit-seen)
    p.prove("an ASCII run can exactly fill the remaining space", ascii_run, over == (seen+run > limit))
    p.prove("ASCII extends both counters without wrapping", z3.And(ascii_run, z3.Not(over)),
            z3.And(total+run <= seen+run, seen+run <= limit))

    # pos is chunk-relative. The saved start and both counters are
    # absolute. No chunk pointer or local position survives a return.
    mark = seen if f["mark"] == "v_seen" else pos
    width = z3.If(byte < 224, 2, z3.If(byte < 240, 3, 4))
    p.prove("remember the absolute offset and at most three pending bytes",
            z3.And(ready, live, start, seen < limit),
            z3.And(mark == seen, 1 <= width-1, width-1 <= 3, total < seen+1))
    left, origin = z3.Ints("left origin")
    pending = z3.And(ready, seen < limit, 0 <= origin, origin < seen, total <= origin,
                     1 <= left, seen-origin+left <= 4)
    after = left-int(f["decrement"])
    amount = z3.If(after == 0, int(f["increment"]), 0)
    p.prove("consume one continuation and keep the original starting position", pending,
            z3.And(0 <= after, after < left, seen+1-origin+after == seen-origin+left))
    p.prove("only the last continuation counts the scalar", pending,
            z3.And(amount == z3.If(left == 1, 1, 0), total+amount <= seen+1, seen+1 <= limit))
    p.prove("EOF rejects exactly the unfinished scalars", z3.And(0 <= left, left <= 3),
            RELATIONS[f["eof"]](left, 0) == (left > 0))
    error = z3.Int("failure")
    p.prove("a prior failure blocks later feeds", z3.And(0 <= error, error <= 2),
            RELATIONS[f["sticky"]](error, 0) == (error > 0))
    return p.goals


def verify(compiler, batch):
    native = extract(compiler, "native")
    wasm = extract(compiler, "wasm32-wasi")
    facts = read(native)
    if read(wasm, WASI_MODEL) != facts:
        raise ValueError("review divergent incremental WebAssembly reader")
    return {"checks": {bits: check(facts, batch, bits) for bits in (32, 64)},
            "native_c_sha256": sha256(native).hexdigest(), "wasi_c_sha256": sha256(wasm).hexdigest(),
            "assumes": ["find_non_ascii returns the exact end of the ASCII run",
                        "chunks arrive once in order, each from valid immutable byte storage"]}
