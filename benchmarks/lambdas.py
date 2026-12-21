"""Compare a scoped captured cutoff with a direct loop and isolate lambda spelling costs."""

import argparse
import json
import os
import re
import shlex
from statistics import median
import subprocess
from tempfile import TemporaryDirectory
from pathlib import Path

from benchmarks.parallel import MONITOR
from benchmarks.pipeline import BATCH, ROOT, SOURCES, run, trial
from bootstrap.sources import compiler_path

ENTRY = ROOT / "examples/threshold.slop"


def translate(source):
    return run([compiler_path(), "--file", ENTRY, "--overlay-stdin"],
               input=source.encode(), stdout=subprocess.PIPE).stdout


def spelling():
    from benchmarks.encodings import counters

    result = {}
    encoders = counters()
    cc = shlex.split(os.environ.get("CC", "cc"))
    with TemporaryDirectory() as name:
        exe = Path(name) / "program"
        for uses in (1, 2, 4, 8):
            counts = {}
            for label, callback in (("named", "inc"), ("inline", "|x| x+1")):
                text = "use std.option.{Option,map,unwrap_or}\n"
                if label == "named":
                    text += "fn inc(x:usize)->usize = x+1\n"
                text += "fn main()->Unit = {\n"
                for n in range(uses):
                    text += f"  print_num(unwrap_or(map(Some({n}),{callback}),0))\n"
                text += "}\n"
                generated = translate(text)
                run([*cc, "-std=c11", "-O2", "-pthread", "-I", ROOT / "bootstrap",
                     "-x", "c", "-", "-lm", "-o", exe], input=generated)
                output = run([exe], capture_output=True)
                if output.stdout != b"".join(b"%d\n" % (i+1) for i in range(uses)) or output.stderr:
                    raise AssertionError("incorrect result in the spelling control")
                counts[label] = {k: encode(text) for k, encode in encoders.items()}
            result[uses] = counts
    return result


def build(work):
    cc = shlex.split(os.environ.get("CC", "cc"))
    version = run([*cc, "--version"], stdout=subprocess.PIPE).stdout.decode().splitlines()[0]
    head, sep, _ = ENTRY.read_text().partition("fn show(")
    if not sep or head.count("    0,\n") != 1 or head.count(",minimum:usize)") != 1:
        raise ValueError("review the current threshold example before adding a starting total")
    head = head.replace(",minimum:usize)", ",minimum seed:usize)").replace("    0,\n", "    seed,\n")
    generated = translate(head + (SOURCES / "threshold.slop").read_text())
    (work / "report.c").write_bytes(generated)
    result = re.search(rb"SL_LOCAL (ty_0R\d+) sl_0_slow\(", generated)
    if not result:
        raise ValueError("missing threshold wrapper")
    run([*cc, "-std=c11", "-O2", "-x", "c", "-", "-o", work / "monitor"], input=MONITOR)
    sizes = {}
    for label, kernel in (("inline", "slow"), ("loop", "direct")):
        exe = work / label
        run([*cc, "-O3", "-std=c11", "-pthread", "-ffunction-sections", "-fdata-sections",
             "-I", ROOT / "bootstrap", "-I", work, "-DCAPTURE_MINIMUM",
             "-DSUM_TYPE=" + result[1].decode(), "-DKERNEL=sl_0_" + kernel,
             SOURCES / "driver.c", "-Wl,--gc-sections",
             *(f"-Wl,--wrap={fn}" for fn in ("malloc", "calloc", "realloc", "free")),
             "-lm", "-o", exe])
        sections = run(["size", "-A", exe], stdout=subprocess.PIPE).stdout.splitlines()
        sizes[label] = next(int(line.split()[1]) for line in sections if line.startswith(b".text "))
    return version, sizes


def measure(trials):
    with TemporaryDirectory() as name:
        work = Path(name)
        compiler, sizes = build(work)
        cases = {}
        for mode in (0, 1):
            samples = {"inline": [], "loop": []}
            reference = None
            for i in range(trials):
                for label in (("loop", "inline") if i%2 else ("inline", "loop")):
                    row = trial(work, label, 256, mode)
                    if any(row[k] for k in ("allocations", "resizes", "releases")):
                        raise AssertionError((label, "allocator call during reduction"))
                    facts = {k: v for k, v in row.items() if k not in ("nanos", "rss_kib")}
                    if reference is not None and reference != facts:
                        raise AssertionError((label, "different answers", reference, facts))
                    reference = facts
                    samples[label].append(row["nanos"])
            cases["overflow" if mode else "sum"] = {
                "checked": reference, "median_ms": {k: median(t)/1e6 for k,t in samples.items()},
                "samples_ns": samples}
        return {"compiler": compiler, "trials": trials, "rows": 256*BATCH,
                "text_bytes": sizes, "cases": cases}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tokens", action="store_true", help="measure callback spelling only")
    parser.add_argument("--trials", type=int, default=10)
    options = parser.parse_args()
    if options.trials <= 0:
        parser.error("use a positive trial count")
    print(json.dumps(spelling() if options.tokens else measure(options.trials), indent=2))
