"""Compare checked sums over a fixed, reusable input batch on 64-bit Linux."""

import argparse
import json
import os
from pathlib import Path
import re
import shlex
from statistics import median
import subprocess
from tempfile import TemporaryDirectory

from benchmarks.parallel import MONITOR
from bootstrap.sources import compiler_path

ROOT = Path(__file__).resolve().parents[1]
SOURCES = Path(__file__).with_name("iteration")
ENTRY = ROOT / "examples/report.slop"
BATCH = 65536
FIELDS = ("consumed", "hits", "unseeded_sum", "last_hit", "allocations", "resizes",
          "releases", "largest_request", "live_bytes_at_growth", "nanos")


def run(cmd, **kwargs):
    return subprocess.run(cmd, check=True, timeout=120, **kwargs)


def build(work):
    cc = shlex.split(os.environ.get("CC", "cc"))
    cxx = shlex.split(os.environ.get("CXX", "c++"))
    rustc = shlex.split(os.environ.get("RUSTC", "rustc"))
    versions = {k: run([*tool, "--version"], stdout=subprocess.PIPE).stdout.decode().splitlines()[0]
                for k, tool in (("cc", cc), ("cxx", cxx), ("rustc", rustc))}
    source = ENTRY.read_bytes() + b"\n" + (SOURCES / "reduce.slop").read_bytes()
    generated = run([compiler_path(), "--file", ENTRY, "--overlay-stdin"],
                    input=source, stdout=subprocess.PIPE).stdout
    (work / "report.c").write_bytes(generated)

    def result_type(func):
        signature = re.search(rb"SL_LOCAL (ty_0R\d+) sl_0_" + func + rb"\(", generated)
        if not signature:
            raise ValueError(f"missing Slop wrapper for {func!r}")
        return signature[1].decode()

    run([*cc, "-std=c11", "-O2", "-x", "c", "-", "-o", work / "monitor"], input=MONITOR)
    run([*cxx, "-std=c++17", "-O3", "-c", SOURCES / "reduce.cpp", "-o", work / "cpp.o"])
    run([*rustc, "--edition=2021", "--crate-type=lib", "--emit=obj", "-O", "-C", "panic=abort",
         SOURCES / "reduce.rs", "-o", work / "rust.o"])
    commands = {"pipeline": ["-DKERNEL=sl_0_piped"], "loop": ["-DKERNEL=sl_0_direct"],
                "cpp": ["-DEXTERNAL", work / "cpp.o"], "rust": ["-DEXTERNAL", work / "rust.o"],
                "outputs": ["-DOUTPUTS"]}
    sizes = {}
    for label, flags in commands.items():
        exe = work / label
        run([*cc, "-std=c11", "-O3", "-ffunction-sections", "-fdata-sections",
             "-I", ROOT / "bootstrap", "-I", work, "-pthread",
             "-DSUM_TYPE=" + result_type(b"piped"), "-DREPORT_TYPE=" + result_type(b"report"),
             SOURCES / "driver.c", *flags, "-Wl,--gc-sections",
             *(f"-Wl,--wrap={name}" for name in ("malloc", "realloc", "calloc", "free")),
             "-lm", "-o", exe])
        table = run(["size", "-A", exe], stdout=subprocess.PIPE).stdout.splitlines()
        sizes[label] = next(int(row.split()[1]) for row in table if row.startswith(b".text "))
    return versions, sizes


def trial(work, label, batches, mode, repeat=False):
    child = run([work / "monitor", work / label, str(BATCH), str(batches), str(mode), str(int(repeat))],
                capture_output=True)
    row = dict(zip(FIELDS, map(int, child.stdout.split()), strict=True))
    row["rss_kib"] = int(child.stderr)
    return row


def measure(trials, repeat=False):
    with TemporaryDirectory(prefix="slop-report-") as directory:
        work = Path(directory)
        versions, sizes = build(work)
        outputs = {key: trial(work, "outputs", 1, mode)
                   for mode, key in enumerate(("both", "overflow", "collect"))}
        for key, sample in outputs.items():
            # These are allocation checks. The failing collection replaces
            # the last selected duration with SIZE_MAX and drops its prefix.
            del sample["nanos"]
            if key != "both":
                del sample["unseeded_sum"]
            sample["values_appended"] = sample["hits"] - int(key == "overflow")
        report = {"versions": versions, "trials": trials, "repeat_input": repeat, "batch_rows": BATCH,
                  "input_bytes": BATCH * 16, "executable_text_bytes": sizes,
                  "outputs": outputs, "sums": []}
        for batches in (16, 256):
            for failure in (False, True):
                samples = {k: [] for k in ("pipeline", "loop", "cpp", "rust")}
                reference = None
                for i in range(trials):
                    # Rotate execution order. Each child warms up on one batch.
                    order = list(samples)
                    offset = i % len(order)
                    for label in order[offset:] + order[:offset]:
                        row = trial(work, label, batches, int(failure), repeat)
                        samples[label].append((row.pop("nanos"), row.pop("rss_kib")))
                        if reference is None:
                            reference = row
                        if reference != row:
                            raise ValueError(f"{label} disagreed on output or allocation counts")
                results = {}
                for label, timings in samples.items():
                    ns = median(t for t, _ in timings)
                    results[label] = {"median_ms": round(ns / 1e6, 3),
                                      "million_rows_s": round(reference["consumed"] * 1000 / ns, 2),
                                      "peak_rss_kib": max(peak for _, peak in timings)}
                report["sums"].append({"batches": batches, "failure": failure,
                                       **reference, "results": results})
        return report


def pipe_tokens():
    """Change just the three call spellings. Require identical generated C."""
    from benchmarks.encodings import counters
    piped = ENTRY.read_bytes().decode()
    direct, changes = re.subn(r"rows \|> (try_fold|collect|try_collect)\(", r"\1(rows,", piped)
    if changes != 3:
        raise ValueError("review report calls before repeating the syntax comparison")

    def compile_report(source):
        return run([compiler_path(), "--file", ENTRY, "--overlay-stdin"],
                   input=source.encode(), stdout=subprocess.PIPE).stdout

    if compile_report(piped) != compile_report(direct):
        raise ValueError("the two spellings produced different C")
    return {name: {"direct": count(direct), "piped": count(piped)} for name, count in counters().items()}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--trials", type=int, default=7)
    parser.add_argument("--repeat-input", action="store_true", help="reuse one status sequence as a control")
    parser.add_argument("--tokens", action="store_true", help="compare only the direct and piped call spellings")
    args = parser.parse_args()
    if args.trials < 1:
        parser.error("trials must be positive")
    print(json.dumps(pipe_tokens() if args.tokens else measure(args.trials, args.repeat_input), indent=2))
