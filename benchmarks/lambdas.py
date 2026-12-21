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


def stream_spellings():
    source = (ROOT / "examples/stream.slop").read_text()
    direct = source
    option = source.replace("use std.stream.", "use std.option.{Option}\nuse std.iter.")
    for before, flat, selected in (
        ("xs |> filter(|x| x%2==0)\n     |> try_fold(0,|acc x| acc +? x)",
         "xs |> try_fold(|x| x%2==0,0,|acc x| acc +? x)",
         "xs |> try_fold(|x| if x%2==0 then Some(x) else None,0,|acc x i| acc +? x)"),
        ("xs |> filter(|x| x>=limit) |> collect", "xs |> collect(|x| x>=limit)",
         "xs |> collect(|x| if x>=limit then Some(x) else None)"),
    ):
        if source.count(before) != 1:
            raise ValueError("review the current stream example and both controls")
        direct = direct.replace(before, flat)
        option = option.replace(before, selected)
    return {"staged": source, "direct": direct, "option": option}


def row_spellings():
    source = (ROOT / "examples/row_error.slop").read_text()
    call = "at_row(sum +? x,i)"
    if source.count(call) != 1 or source.count("RowError,at_row") != 1:
        raise ValueError("review the row error example and controls")
    mapped = source.replace("RowError,at_row}", "RowError}\nuse std.result.{map_error}")
    matched = source.replace("RowError,at_row", "RowError")
    return {"at_row": source,
            "map_error": mapped.replace(call, "map_error(sum +? x,|e| RowError(i,e))"),
            "match": matched.replace(call, "match sum +? x { Ok(n)=>Ok(n),Err(e)=>Err(RowError(i,e)) }")}


def spelling(stream=False, row_errors=False):
    from benchmarks.encodings import counters

    result = {}
    encoders = counters()
    cc = shlex.split(os.environ.get("CC", "cc"))
    with TemporaryDirectory() as name:
        exe = Path(name) / "program"

        def checked(text, expected):
            generated = translate(text)
            run([*cc, "-std=c11", "-O2", "-pthread", "-I", ROOT / "bootstrap",
                 "-x", "c", "-", "-lm", "-o", exe], input=generated)
            output = run([exe], capture_output=True)
            if output.stdout != expected or output.stderr:
                raise AssertionError("incorrect result in the spelling control")
            return {k: encode(text) for k, encode in encoders.items()}

        if row_errors:
            expected = b"6\noverflow at row 3\noverflow at row 2\n"
            return {k: checked(text, expected) for k, text in row_spellings().items()}
        if stream:
            return {k: checked(text, b"6\n3\n4\noverflow\n") for k, text in stream_spellings().items()}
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
                counts[label] = checked(text, b"".join(b"%d\n" % (i + 1) for i in range(uses)))
            result[uses] = counts
    return result


def build(work, stream=False, row_errors=False):
    cc = shlex.split(os.environ.get("CC", "cc"))
    version = run([*cc, "--version"], stdout=subprocess.PIPE).stdout.decode().splitlines()[0]
    loop = (SOURCES / "threshold.slop").read_text()
    if row_errors:
        head = (SOURCES / "row_error.slop").read_text()
        loop = ""
    elif stream:
        head = (SOURCES / "stream.slop").read_text()
        loop = loop.replace("Overflow", "At")
    else:
        head, sep, _ = ENTRY.read_text().partition("fn show(")
        if not sep or head.count("    0,\n") != 1 or head.count(",minimum:usize)") != 1:
            raise ValueError("review the current threshold example before adding a starting total")
        head = head.replace(",minimum:usize)", ",minimum seed:usize)").replace("    0,\n", "    seed,\n")
    generated = translate(head + loop)
    (work / "report.c").write_bytes(generated)
    entry = b"located" if row_errors else b"slow"
    result = re.search(rb"SL_LOCAL (ty_0R\d+) sl_0_" + entry + rb"\(", generated)
    if not result:
        raise ValueError("missing threshold wrapper")
    run([*cc, "-std=c11", "-O2", "-x", "c", "-", "-o", work / "monitor"], input=MONITOR)
    sizes = {}
    kernels = {"inline": "slow"}
    if row_errors:
        kernels = {"at_row": "located", "map_error": "mapped", "match": "matched"}
    elif stream:
        kernels = {"stream": "slow", "matched": "matched", "guarded": "guarded"}
    kernels["loop"] = "direct"
    for label, kernel in kernels.items():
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


def measure(trials, stream=False, row_errors=False):
    with TemporaryDirectory() as name:
        work = Path(name)
        compiler, sizes = build(work, stream, row_errors)
        cases = {}
        for mode in (0, 1):
            samples = {label: [] for label in sizes}
            reference = None
            order = list(samples)
            for _ in range(trials):
                for label in order:
                    row = trial(work, label, 256, mode)
                    if any(row[k] for k in ("allocations", "resizes", "releases")):
                        raise AssertionError((label, "allocator call during reduction"))
                    facts = {k: v for k, v in row.items() if k not in ("nanos", "rss_kib")}
                    if reference is not None and reference != facts:
                        raise AssertionError((label, "different answers", reference, facts))
                    reference = facts
                    samples[label].append(row["nanos"])
                order = order[1:] + order[:1]
            cases["overflow" if mode else "sum"] = {
                "checked": reference, "median_ms": {k: median(t)/1e6 for k,t in samples.items()},
                "samples_ns": samples}
        return {"compiler": compiler, "trials": trials, "rows": 256*BATCH,
                "text_bytes": sizes, "cases": cases}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tokens", action="store_true", help="count the runnable spelling controls")
    kind = parser.add_mutually_exclusive_group()
    kind.add_argument("--stream", action="store_true", help="use the scoped filter examples")
    kind.add_argument("--row-errors", action="store_true", help="preserve the original error and its row")
    parser.add_argument("--trials", type=int, default=10)
    options = parser.parse_args()
    if options.trials <= 0:
        parser.error("use a positive trial count")
    report = (spelling(options.stream, options.row_errors) if options.tokens
              else measure(options.trials, options.stream, options.row_errors))
    print(json.dumps(report, indent=2))
