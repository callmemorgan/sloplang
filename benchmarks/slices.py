"""Run the same sums on overlapping borrowed and copied windows."""

import argparse
import json
import os
from pathlib import Path
import shlex
from statistics import median
import subprocess
from tempfile import TemporaryDirectory
from time import perf_counter_ns

from benchmarks.lambdas import translate
from benchmarks.pipeline import ROOT, run


WIDTH, STEP, WINDOWS = 32768, 64, 512
SOURCE = """fn total(in xs:[u32])->u64 !{} = {
  let mut n:u64=0
  for i in 0..xs.len { n=n+u64(xs[i]) }
  n
}
fn main()->Unit = {
  let mut samples=Vec[u32]()
  let width=parse_num(arg(0))
  let step=parse_num(arg(1))
  let count=parse_num(arg(2))
  for i in 0..width+step*count { samples.push(u32(i)) }
  let mut sum:u64=0
  for i in 0..count {
    let start=i*step
    let part=samples[start..start+width]
    sum=sum+total(part)
  }
  print_num(sum)
}
"""


def compile_source(cc, exe, text, trace=False):
    args = ["-DSLOP_VEC_TRACE"] if trace else []
    run([*cc, "-O3", "-std=c11", "-pthread", "-I", ROOT / "bootstrap", *args,
         "-x", "c", "-", "-lm", "-o", exe], input=translate(text))


def spelling(work, cc):
    from benchmarks.encodings import counters

    whole = (ROOT / "examples/stream.slop").read_text()
    view = whole.replace("in xs:Vec[u32]", "in xs:[u32]")
    if whole.count("in xs:Vec[u32]") != 3:
        raise ValueError("review the read-only stream parameters")
    counts = {}
    encoders = counters()
    for name, text in (("whole", whole), ("slice", view)):
        exe = work / name
        compile_source(cc, exe, text)
        result = run([exe], capture_output=True)
        if result.stdout != b"6\n3\n4\noverflow\n" or result.stderr:
            raise AssertionError("incorrect result for " + name)
        counts[name] = {k: encode(text) for k, encode in encoders.items()}
    return counts


def measure(trials):
    cc = shlex.split(os.environ.get("CC", "cc"))
    version = run([*cc, "--version"], capture_output=True).stdout.decode().splitlines()[0]
    args = list(map(str, (WIDTH, STEP, WINDOWS)))
    expected = sum(WIDTH * (2 * i * STEP + WIDTH - 1) // 2 for i in range(WINDOWS))
    copy = "use std.vec.{copy}\n" + SOURCE.replace(
        "part=samples[start..start+width]", "part=copy(samples[start..start+width])")
    with TemporaryDirectory() as tmp:
        work = Path(tmp)
        spelling_counts = spelling(work, cc)
        samples = {}
        allocations = {}
        for label, text, owners in (("borrow", SOURCE, 1), ("copy", copy, 1 + WINDOWS)):
            exe = work / label
            compile_source(cc, exe, text, trace=True)
            trace = run([exe, *args], capture_output=True)
            if trace.stdout != f"{expected}\n".encode() or trace.stderr.splitlines() != (
                    [b"vec alloc"] + [b"vec alloc", b"vec free"] * (owners - 1) + [b"vec free"]):
                raise AssertionError("unexpected sum or lifetime trace for " + label)
            allocations[label] = owners
            compile_source(cc, exe, text)
            samples[label] = []
        for i in range(trials + 1):
            for label in (reversed(samples) if i % 2 else samples):
                start = perf_counter_ns()
                result = run([work / label, *args], capture_output=True)
                elapsed = perf_counter_ns() - start
                if result.stdout != f"{expected}\n".encode() or result.stderr:
                    raise AssertionError("incorrect timed sum for " + label)
                if i:
                    samples[label].append(elapsed)
        return {"compiler": version, "tokens": spelling_counts, "windows": WINDOWS, "width": WIDTH,
                "step": STEP, "sum": expected, "vector_owners": allocations, "trials": trials,
                "median_ms": {k: median(v) / 1e6 for k, v in samples.items()}, "samples_ns": samples}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--trials", type=int, default=12)
    options = parser.parse_args()
    if options.trials < 1:
        parser.error("use a positive trial count")
    print(json.dumps(measure(options.trials), indent=2))
