"""Measure the validated status example on Linux with ELF and GNU binutils."""

import argparse
import json
import os
from pathlib import Path
import re
import shlex
from statistics import median
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import perf_counter_ns

from bootstrap.sources import compiler_path


ROOT = Path(__file__).resolve().parents[1]
ADAPTER = """#define main slop_example
#include "example.c"
#undef main
bool validated(uint32_t n) { return sl_0_selected(n); }
bool direct(uint32_t n) { return n >= 500 && n < 600; }
"""


def kernel(work, cc):
    obj = work / "status.o"
    subprocess.run([*cc, "-std=c11", "-O3", "-ffunction-sections", "-I", ROOT / "bootstrap",
                    "-pthread", "-c", work / "adapter.c", "-o", obj], check=True, timeout=60)
    bodies = {}
    for name in ("validated", "direct"):
        section = ".text." + name
        dest = work / (name + ".bin")
        subprocess.run(["objcopy", "--dump-section", f"{section}={dest}", obj, work / "copy.o"],
                       check=True, timeout=10)
        data = dest.read_bytes()
        if not data:
            raise ValueError(f"missing code for {name}")
        # Identical placeholder bytes can refer to different external symbols.
        relocations = subprocess.check_output(["objdump", "-r", "-j", section, obj], timeout=10)
        bodies[name] = {"bytes": len(data), "hex": data.hex(),
                        "relocations": bool(re.search(rb"(?m)^\s*[0-9a-fA-F]+\s+\S+", relocations))}
    comparable = not any(row["relocations"] for row in bodies.values())
    return {"compiler": subprocess.check_output([*cc, "--version"], text=True).splitlines()[0],
            "bodies": bodies, "identical": bodies["validated"] == bodies["direct"] if comparable else None}


def proof(exe, trials):
    # Include startup, native checking, both modules, Z3 and the revision recheck.
    env = dict(os.environ, PYTHON=sys.executable, SLOPC=str(exe))
    times = []
    for _ in range(trials):
        start = perf_counter_ns()
        result = subprocess.check_output([ROOT / "slop", "focus", "selected", "--file",
                                          "examples/contracts/validated.slop", "--prove", "--json"],
                                         cwd=ROOT, env=env, timeout=30)
        times.append(perf_counter_ns() - start)
        data = json.loads(result)
        if data["proved"] != "selected" or len(data.get("invariants", ())) != 1:
            raise ValueError("expected a proof with a status invariant")
    return {"trials": trials, "median_ms_without_cache": round(median(times) / 1e6, 2),
            "functions": len(data["functions"]), "obligations": data["obligations"]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--trials", type=int, default=5)
    args = parser.parse_args()
    if args.trials < 1:
        parser.error("trials must be positive")
    exe = compiler_path()
    with TemporaryDirectory() as directory:
        work = Path(directory)
        (work / "example.c").write_bytes(subprocess.check_output(
            [exe, "--file", "examples/status.slop"], cwd=ROOT, timeout=30))
        (work / "adapter.c").write_text(ADAPTER)
        report = kernel(work, shlex.split(os.environ.get("CC", "cc")))
        print(json.dumps({"machine": os.uname().machine, "kernel": report,
                          "proof": proof(exe, args.trials)}, indent=2))


if __name__ == "__main__":
    main()
