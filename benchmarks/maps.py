"""Measure std.map on inventory rows and the local names from a real self-build."""

from collections import Counter
import json
import os
from pathlib import Path
import shlex
import shutil
from statistics import median
import subprocess
from tempfile import TemporaryDirectory

from bootstrap.sources import compiler_path, compiler_source


ROOT = Path(__file__).resolve().parents[1]
COMPILER = compiler_path()
RUNTIME = ROOT / "bootstrap"


def replace_once(source, target, replacement):
    if source.count(target) != 1:
        raise ValueError(f"expected one occurrence of {target!r}")
    return source.replace(target, replacement)


def build(exe, generated, *, counters=False, optimize="-O2"):
    cc = shlex.split(os.environ.get("CC", "cc"))
    flags = ["-I", exe.parent, "-DSLOP_VEC_TRACE"] if counters else []
    subprocess.run([*cc, "-std=c11", optimize,
                    "-pthread", *flags, "-I", RUNTIME, "-x", "c", "-", "-lm", "-o", exe],
                   input=generated, check=True, timeout=120)
    return exe


def trace_bindings(work):
    # Add logging to a temporary compiler. Input to both compilers stays unchanged.
    source = compiler_source()
    push = "self.locals.push(Binding(name,ty,can_write))"
    rewind = 'ensure(count<=self.locals.len,"invalid scope")'
    find = "while i>0 && self.locals[i-1].name!=name decreases i { i=i-1 }"
    traced = replace_once(source, push, '{ err_bytes("+")\n err_line(name)\n ' + push + " }")
    traced = replace_once(traced, rewind, 'err_bytes("-")\n err_line(number_text(count))\n ' + rewind)
    traced = replace_once(traced, find, find + """
 err_bytes("?")
 err_bytes(number_text(i))
 err_bytes(" ")
 err_line(name)""")

    def compile_source(text):
        return subprocess.check_output([COMPILER, "--compiler"], input=text.encode(), timeout=30)

    exe = build(work / "trace", compile_source(traced), optimize="-O0")
    run = subprocess.run([exe, "--compiler"], input=source.encode(), capture_output=True,
                         timeout=60, check=True)
    if run.stdout != compile_source(source):
        raise ValueError("logging changed the self-build")
    return run.stderr


def describe(events):
    depth = peak = comparisons = 0
    counts = Counter()
    for line in events.splitlines():
        op, data = line[:1], line[1:]
        counts[op] += 1
        if op == b"+":
            depth += 1
            peak = max(peak, depth)
        elif op == b"-" and 0 <= int(data) <= depth:
            depth = int(data)
        elif op == b"?":
            slot = int(data.split(b" ", 1)[0])
            if not 0 <= slot <= depth:
                raise ValueError("invalid local slot")
            comparisons += depth - slot + int(slot != 0)
        else:
            raise ValueError(f"invalid local name trace {line!r}")
    if not counts[b"?"] or not peak or depth:
        raise ValueError("empty or incomplete binding trace")
    return dict(binds=counts[b"+"], rewinds=counts[b"-"], lookups=counts[b"?"],
                peak_depth=peak, reverse_scan_comparisons=comparisons)


def traced_headers(work):
    # Observe writes and growth at the actual helpers. Keep the timed binary clean.
    shutil.copy(RUNTIME / "system.h", work)
    vector = (RUNTIME / "vector.h").read_text()
    for op, helper in (("push", "slop_vec_append"), ("set", "slop_vec_replace"),
                       ("set", "slop_vec_replace_plain")):
        signature, = (line for line in vector.splitlines() if line.startswith(f"static inline void {helper}("))
        marker = f'fprintf(stderr, "{op} %zu %zu %zu\\n", width, owner->len, owner->cap);'
        vector = replace_once(vector, signature, signature + "\n    " + marker)
    (work / "vector.h").write_text(vector)
    collections = (RUNTIME / "collections.h").read_text()
    copy = "uint8_t *copy = slop_alloc_bytes_in(arena, n);"
    watch = 'fprintf(stderr, "snapshot %zu\\n", n);'
    (work / "collections.h").write_text(replace_once(collections, copy, watch + "\n    " + copy))


def storage(log):
    stats = Counter(alloc=0, free=0, growth_calls=0, growth_live_bytes=0,
                    push=0, set=0, slot_bytes_written=0, snapshot_bytes=0)
    for line in log.decode().splitlines():
        op, *args = line.split()
        if op == "vec" and args in (["alloc"], ["free"]):
            stats[args[0]] += 1
        elif op == "snapshot":
            stats["snapshot_bytes"] += int(args[0])
        elif op in ("push", "set"):
            width, size, cap = map(int, args)
            stats[op] += 1
            stats["slot_bytes_written"] += width
            if op == "push" and size == cap and cap:
                stats["growth_calls"] += 1
                stats["growth_live_bytes"] += size * width
        else:
            raise ValueError(f"unexpected diagnostic {line!r}")
    if not stats["push"] or not stats["alloc"] or stats["alloc"] != stats["free"]:
        raise ValueError(f"missing or unbalanced storage trace {stats}")
    return dict(stats)


def main():
    with TemporaryDirectory() as directory:
        work = Path(directory)
        events = trace_bindings(work)
        report = describe(events)

        def generate(file):
            return subprocess.check_output([COMPILER, "--std-root", ROOT / "std", "--file", ROOT / file],
                                           timeout=30)

        replay = generate("benchmarks/map_bindings.slop")
        exe = build(work / "replay", replay)
        traced_headers(work)
        counted = build(work / "counted", replay, counters=True)
        samples = {"vector": [], "map": []}
        for mode in samples:
            run = subprocess.run([counted, mode, "1", "trace"], input=events, capture_output=True,
                                 check=True, timeout=30)
            _, start, tail = run.stderr.partition(b"begin replay\n")
            log, end, _ = tail.partition(b"end replay\n")
            if not start or not end:
                raise ValueError(f"incomplete {mode} replay")
            report[mode] = storage(log)
        repeats = 100
        for i in range(7):
            for mode in (samples if i % 2 == 0 else reversed(samples)):
                elapsed = subprocess.check_output([exe, mode, str(repeats)], input=events, timeout=60)
                samples[mode].append(int(elapsed) / repeats)
        for mode, times in samples.items():
            report[mode]["median_ms_per_replay"] = median(times)

        inventory = build(work / "inventory", generate("examples/inventory.slop"), counters=True)
        keys = [b"part-%04d" % i for i in range(4096)]
        rows = b"".join(k + b" 1\n" + k + b" 2\n" for k in reversed(keys))
        run = subprocess.run([inventory], input=rows, capture_output=True, check=True, timeout=30)
        if run.stdout != b"".join(k + b" 3\n" for k in keys):
            raise ValueError("incorrect inventory")
        print(json.dumps({"bindings": report, "inventory": storage(run.stderr)}, indent=2))


if __name__ == "__main__":
    main()
