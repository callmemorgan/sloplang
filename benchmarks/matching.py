"""Compare ways to use a signed Option before a checked addition."""

import json
import os
from pathlib import Path
import shlex
import subprocess
from tempfile import TemporaryDirectory

from benchmarks.encodings import counters
from benchmarks.pipeline import ROOT, run
from bootstrap.sources import compiler_path
from tools.focus import Program


ENTRY = ROOT / "examples/adjust.slop"
SIGNATURE = "fn adjust(reading:Option[i16],bias:i16)->Result[i16,Overflow] !{}"
CHOICE = "match reading { None => 0, Some(n) => n }"
BODY = "= {\n  let value = " + CHOICE + "\n  value +? bias\n}"
INLINE = "(" + CHOICE + ") +? bias"
OUTPUT = b"-7\n25\noverflow\noverflow\n"


def cases():
    local = ENTRY.read_text()
    if local.count(SIGNATURE + "\n" + BODY) != 1 or local.count("use std.option.{Option}") != 1:
        raise ValueError("review the adjust example and its controls")
    helper = ("fn value(reading:Option[i16])->i16 !{} = " + CHOICE + "\n\n"
              + SIGNATURE + "\n= value(reading) +? bias")
    named = local.replace(SIGNATURE + "\n" + BODY, helper)
    library = local.replace("use std.option.{Option}", "use std.option.{Option,unwrap_or}")
    library = library.replace(BODY, "= unwrap_or(reading,0) +? bias")
    inline = local.replace(BODY, "= " + INLINE)
    yield "constant", {"helper": named, "match": local, "inline": inline, "unwrap_or": library}, OUTPUT

    # An eager unwrap_or would print for present readings as well.
    def log_missing(source):
        return source.replace("!{}", "!{io}").replace("None => 0", 'None => { print_line("missing")\n    0 }')

    logged = {name: log_missing(text) for name, text in (("helper", named), ("match", local), ("inline", inline))}
    yield "log_on_missing", logged, b"missing\n" + OUTPUT


def edit_cost(encoders, generated):
    """One cold replacement of the local binding with an inline match."""
    program = Program.load(ENTRY)
    context = program.context("adjust")
    checked = program.check("adjust", INLINE, against=program.revision("adjust"))
    if checked != generated:
        raise AssertionError("edited body differs from a full build")
    return {name: {"file_plus_body": encode(program.data.decode()) + encode(INLINE),
                   "focus_plus_body": encode(context) + encode(INLINE)}
            for name, encode in encoders.items()}


def measure():
    encoders = counters()
    cc = shlex.split(os.environ.get("CC", "cc"))
    results = {}
    with TemporaryDirectory() as name:
        exe = Path(name) / "adjust"
        for case, programs, expected in cases():
            results[case] = {}
            for label, source in programs.items():
                code = run([compiler_path(), "--file", ENTRY, "--overlay-stdin"],
                           input=source.encode(), stdout=subprocess.PIPE).stdout
                run([*cc, "-O2", "-std=c11", "-pthread", "-I", ROOT / "bootstrap",
                     "-x", "c", "-", "-lm", "-o", exe], input=code)
                output = run([exe], capture_output=True)
                if output.stdout != expected or output.stderr:
                    raise AssertionError(f"unexpected result for {case} {label}")
                results[case][label] = {k: encode(source) for k, encode in encoders.items()}
                if (case, label) == ("constant", "inline"):
                    results["edit"] = edit_cost(encoders, code)
    return results


if __name__ == "__main__":
    print(json.dumps(measure(), indent=2))
