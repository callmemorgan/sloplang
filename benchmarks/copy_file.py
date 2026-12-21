"""Check binary copies under a fixed Linux address-space limit and record peak RSS."""

import json
import os
from pathlib import Path
import resource
import shlex
import subprocess
import sys
from tempfile import TemporaryDirectory

from benchmarks.parallel import MONITOR
from benchmarks.pipeline import ROOT, run
from bootstrap.sources import compiler_path


MIB = 1024 * 1024
LIMIT = 16 * MIB
SIZES = (1, 16, 128)
TRIALS = 3


def bounded():
    # Applied to the small monitor before exec. Its child inherits this cap.
    resource.setrlimit(resource.RLIMIT_AS, (LIMIT, LIMIT))


def measure():
    if not sys.platform.startswith("linux"):
        raise SystemExit("copy_file requires Linux")
    cc = shlex.split(os.environ.get("CC", "cc"))
    version = run([*cc, "--version"], stdout=subprocess.PIPE).stdout.decode().splitlines()[0]
    entry = ROOT / "examples/copy_file.slop"
    code = run([compiler_path(), "--file", entry], stdout=subprocess.PIPE).stdout
    cases = []
    with TemporaryDirectory() as name:
        work = Path(name).resolve()
        app, monitor = work / "copy", work / "monitor"
        run([*cc, "-std=c11", "-O2", "-pthread", "-I", ROOT / "bootstrap", "-x", "c", "-",
             "-lm", "-o", app], input=code)
        run([*cc, "-std=c11", "-O2", "-x", "c", "-", "-o", monitor], input=MONITOR)
        src, dst = work / "input", work / "new"
        block = bytes(range(256)) * 256
        for size in SIZES:
            with src.open("wb") as stream:
                for i in range(size*MIB//len(block)):
                    stream.write(i.to_bytes(8, "little") + block[8:])
            peaks = []
            for _ in range(TRIALS):
                trial = run([monitor, app, src, dst], capture_output=True, preexec_fn=bounded)
                if trial.stdout or not trial.stderr.strip().isdigit():
                    raise AssertionError(f"unexpected program output for {size} MiB")
                peaks.append(int(trial.stderr))
                with src.open("rb") as original, dst.open("rb") as copied:
                    while chunk := original.read(MIB):
                        if copied.read(len(chunk)) != chunk:
                            raise AssertionError("copy differs from input")
                    if copied.read(1):
                        raise AssertionError("unexpected trailing bytes")
                dst.unlink()
            cases.append({"input_mib": size, "peak_kib": max(peaks), "max_rss_kib": peaks})
    return {"compiler": version, "address_limit_mib": LIMIT // MIB, "trials": TRIALS, "cases": cases}


if __name__ == "__main__":
    print(json.dumps(measure(), indent=2))
