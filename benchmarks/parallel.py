"""Check ordered pipe throughput and peak RSS on a fixed 64 MiB input on Linux."""

import filecmp
import json
import os
from pathlib import Path
import shlex
from statistics import median
import subprocess
import tempfile
import time

ROOT = Path(__file__).resolve().parents[1]
RECORDS = 2048
WIDTH = 32768

# Start the measured child from a small native process. Forking directly
# from Python would charge the runner for the interpreter's resident heap.
MONITOR = rb"""
#define _GNU_SOURCE
#include <errno.h>
#include <stdio.h>
#include <sys/resource.h>
#include <sys/wait.h>
#include <unistd.h>
int main(int argc, char **argv) {
    if (argc < 2) return 2;
    pid_t child = fork();
    if (child < 0) return 2;
    if (child == 0) { execv(argv[1], argv + 1); _exit(127); }
    struct rusage usage;
    int status;
    while (wait4(child, &status, 0, &usage) < 0) {
        if (errno != EINTR) return 2;
    }
    if (!WIFEXITED(status) || WEXITSTATUS(status) || !usage.ru_maxrss) return 1;
    fprintf(stderr, "%ld\n", usage.ru_maxrss);
    return 0;
}
"""


def measure():
    binary = ROOT / "build/sparallel"
    if not binary.is_file():
        raise SystemExit("Run make apps first.")
    with tempfile.TemporaryDirectory(prefix="slop-pipe-") as folder:
        root = Path(folder)
        monitor, source, output = root / "measure", root / "input", root / "output"
        cc = shlex.split(os.environ.get("CC", "cc"))
        subprocess.run([*cc, "-std=c11", "-O2", "-x", "c", "-", "-o", monitor],
                       input=MONITOR, check=True, timeout=60)
        with source.open("wb") as stream:
            for i in range(RECORDS):
                stream.write(f"{i} ".encode().ljust(WIDTH - 1, b"x") + b"\n")
        samples = {1: [], 4: []}
        for trial in range(5):
            for jobs in ((1, 4) if trial % 2 == 0 else (4, 1)):
                with source.open("rb") as inp, output.open("wb") as dest:
                    start = time.monotonic()
                    result = subprocess.run([monitor, binary, "-k", "-j", str(jobs), "--pipe", "/bin/cat"],
                                            stdin=inp, stdout=dest, stderr=subprocess.PIPE, timeout=120)
                    elapsed = time.monotonic() - start
                filecmp.clear_cache()
                if result.returncode or not filecmp.cmp(source, output, shallow=False):
                    raise RuntimeError(f"failed with {jobs} workers, status {result.returncode}, "
                                       f"stderr {result.stderr[:200]!r}")
                samples[jobs].append((elapsed, int(result.stderr)))
        for jobs, values in samples.items():
            seconds = median(t for t, _ in values)
            yield {"workers": jobs, "records": RECORDS, "bytes": RECORDS * WIDTH, "runs": len(values),
                   "median_seconds": round(seconds, 4), "jobs_per_second": round(RECORDS / seconds),
                   "max_rss_kib": max(peak for _, peak in values)}


if __name__ == "__main__":
    print(json.dumps(list(measure()), indent=2))
