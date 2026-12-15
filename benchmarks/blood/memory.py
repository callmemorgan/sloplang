"""Measure peak RSS on growing stdin streams. This has no effect on speed scores."""

import argparse
import hashlib
import json
from pathlib import Path
import re
import shutil
import statistics
import subprocess
import tempfile

from . import releases, run


COMMANDS = {"grep": ("-i", "error"), "awk": ('{$2="X"; print}',), "jq": ("-s", "length")}
TIME = Path("/usr/bin/time")


def stream(tool, batches):
    """Return input and independently calculated output for a fixed-width workload."""
    if tool == "jq":
        chunk = b"".join(b'{"item":%d,"region":"north","labels":["review","asset"]}\n' % i
                         for i in range(1000))
        return chunk * batches, f"{batches * 1000}\n".encode()
    rows = [b"worker-%03d %s latency=%04d retries=0 region=west action=fetch\n"
            % (i, b"ERROR" if i % 7 == 0 else b"DEBUG", i * 3) for i in range(1000)]
    if tool == "grep":
        expected = b"".join(rows[::7])
    elif tool == "awk":
        expected = b"".join(row.replace(b" ERROR ", b" X ").replace(b" DEBUG ", b" X ")
                            for row in rows)
    else:
        raise ValueError("unknown stream")
    return b"".join(rows) * batches, expected * batches


def measure(exe, args, raw, expected):
    # Put GNU time *inside* the sandbox. Its child starts with a fresh address
    # space, so the parent's Python heap and bwrap's peak are not counted.
    command = run.sandbox() + [
        "--ro-bind", TIME, "/bin/time", "--ro-bind", exe, "/bin/tool", "--chdir", "/tmp",
        "/bin/time", "-f", "rss=%M", "--", "/bin/tool", *args,
    ]
    result = subprocess.run(command, input=raw, capture_output=True, timeout=run.TIMEOUT)
    peak = re.fullmatch(rb"rss=(\d+)\n", result.stderr)
    if result.returncode or result.stdout != expected or not peak or not int(peak[1]):
        raise ValueError(f"{exe.name} failed the output, status or RSS check")
    return int(peak[1])


def compare(app_dir, reference_dir, earlier_dir=None, trials=3):
    if not TIME.is_file():
        raise ValueError(f"install GNU time at {TIME} to measure RSS")
    versions = releases.verify(reference_dir)
    programs = {"blood": (reference_dir, "b"), "slop": (app_dir, "s")}
    if earlier_dir:
        programs["earlier"] = (earlier_dir, "s")
    with tempfile.TemporaryDirectory() as folder:
        paths, digests = {}, {}
        for label, (directory, prefix) in programs.items():
            paths[label] = {}
            digests[label] = {}
            for tool in COMMANDS:
                exe = Path(folder) / (label + "-" + tool)
                shutil.copyfile(directory / (prefix + tool), exe)
                exe.chmod(0o500)
                checksum = run.digest(exe)
                if label == "blood" and checksum != releases.RELEASES[tool][2]:
                    raise ValueError("reference executable changed while copying")
                paths[label][tool] = exe
                digests[label][tool] = checksum
        rows = []
        for tool, args in COMMANDS.items():
            for batches in (128, 512):
                raw, expected = stream(tool, batches)
                reads = {name: [] for name in programs}
                for i in range(trials):
                    for name in (programs if i % 2 == 0 else reversed(programs)):
                        reads[name].append(measure(paths[name][tool], args, raw, expected))
                rows.append({"tool": tool, "args": args, "input_bytes": len(raw),
                             "input_sha256": hashlib.sha256(raw).hexdigest(),
                             "expected_sha256": hashlib.sha256(expected).hexdigest(),
                             "rss_kib": reads, "median_kib": {name: statistics.median(values)
                                                              for name, values in reads.items()}})
    return {"versions": versions, "binary_sha256": digests, "trials": trials,
            "script_sha256": run.digest(Path(__file__)), "rows": rows}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--reference-dir", type=Path, default=releases.DEFAULT_DIR)
    parser.add_argument("--app-dir", type=Path, default=run.BUILD)
    parser.add_argument("--earlier-dir", type=Path, help="optional previous Slop executable directory")
    parser.add_argument("--json", action="store_true", help="include digests and all samples")
    args = parser.parse_args()
    try:
        report = compare(args.app_dir, args.reference_dir, args.earlier_dir)
    except (OSError, RuntimeError, ValueError, subprocess.TimeoutExpired) as exc:
        parser.exit(2, f"Cannot complete memory probe. {exc}\n")
    if args.json:
        print(json.dumps(report, indent=2))
    else:
        print("Median peak RSS in MiB with matching output on all three runs")
        for row in report["rows"]:
            peak = "    ".join(f"{name} {kib / 1024:.2f}" for name, kib in row["median_kib"].items())
            print(f"{row['tool']:<4} {row['input_bytes'] / 2**20:5.1f} MiB stdin    {peak}")


if __name__ == "__main__":
    main()
