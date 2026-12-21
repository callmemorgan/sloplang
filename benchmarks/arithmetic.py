"""Count equivalent checked sums, including the cost of preserving a row index."""

import json
import os
from pathlib import Path
import shlex
import subprocess
from tempfile import TemporaryDirectory

from benchmarks.encodings import counters
from benchmarks.pipeline import ROOT, run
from bootstrap.sources import compiler_path


INDEXED = ROOT / "examples/sum_even.slop"
SCALAR = """use std.arithmetic.{Overflow}
fn plus(a b:u32)->Result[u32,Overflow] = a +? b
fn show(a b:u32)->Unit = match plus(a,b) {
  Ok(n)=>print_num(n),
  Err(e)=>print_line("overflow")
}
fn main()->Unit = {
  show(2,4)
  show(4294967295,0)
  show(4294967295,1)
}
"""


def cases():
    simple = SCALAR.replace("a +? b", "if b>4294967295-a then Err(Overflow) else Ok(a+b)")
    yield "scalar", simple, SCALAR, b"6\n4294967295\noverflow\n"
    indexed = INDEXED.read_text()
    guard = indexed
    for before, after in (
        ("use std.arithmetic.{Overflow}\n", ""),
        ("use std.result.{map_error}\n", ""),
        ("map_error(sum +? x,|e| At(i))", "if x>4294967295-sum then Err(At(i)) else Ok(sum+x)"),
    ):
        if guard.count(before) != 1:
            raise ValueError("review the row-indexed example and the guard control")
        guard = guard.replace(before, after)
    yield "indexed", guard, indexed, b"6\noverflow at row 3\n"


def measure():
    encoders = counters()
    cc = shlex.split(os.environ.get("CC", "cc"))
    results = {}
    with TemporaryDirectory() as name:
        exe = Path(name) / "sum"
        for case, guard, operator, expected in cases():
            results[case] = {}
            for label, source in (("guard", guard), ("operator", operator)):
                c = run([compiler_path(), "--file", INDEXED, "--overlay-stdin"],
                        input=source.encode(), stdout=subprocess.PIPE).stdout
                run([*cc, "-O2", "-std=c11", "-pthread", "-I", ROOT / "bootstrap",
                     "-x", "c", "-", "-lm", "-o", exe], input=c)
                output = run([exe], capture_output=True)
                if output.stdout != expected or output.stderr:
                    raise AssertionError(f"unexpected result for {case} {label}")
                results[case][label] = {k: encode(source) for k, encode in encoders.items()}
    return results


if __name__ == "__main__":
    print(json.dumps(measure(), indent=2))
