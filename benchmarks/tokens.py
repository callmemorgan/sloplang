"""Count complete, unmodified source files. Run make benchmark to exercise both sides first."""

import argparse
import json
from pathlib import Path
import subprocess

from bootstrap.sources import source_paths
from .encodings import counters, tokenizer_options


ROOT = Path(__file__).resolve().parent.parent
SCALARS = ("advance", "gap", "mid", "transfer")


def git(*args):
    return subprocess.check_output(["git", *args], cwd=ROOT)


def inputs(commit=None):
    compiler = source_paths(ROOT, "compiler/*.slop")
    apps = source_paths(ROOT, "apps/**/*.slop")
    support = ROOT / "bootstrap"
    library = ROOT / "std/core.slop"
    # All handwritten native headers plus the compiler driver. The generated
    # core header is a second copy of the standard library, outside the compiler.
    runtime = source_paths(support, "*.h") + [support / "compile_driver.c"]
    core = [library] if library.exists() else []
    if commit:
        tree = git("ls-tree", "-r", "--name-only", commit, "--", "compiler", "apps", "bootstrap",
                   "std/core.slop")
        paths = [p for p in tree.decode().splitlines() if not any(part.startswith(".") for part in p.split("/"))]
        compiler = [ROOT / p for p in paths if p.startswith("compiler/") and p.endswith(".slop")]
        apps = [ROOT / p for p in paths if p.startswith("apps/") and p.endswith(".slop")]
        runtime = [ROOT / p for p in paths if p == "bootstrap/compile_driver.c" or
                   (p.startswith("bootstrap/") and p.count("/") == 1 and p.endswith(".h"))]
        core = [library] if "std/core.slop" in paths else []
    runtime = [p for p in runtime if p.name != "core.h"]
    return {
        "Slop compiler": compiler,
        "Python compiler": [ROOT / "benchmarks/python/slopc.py"],
        "Native C support": runtime,
        "Slop core library": core,
        "Slop apps": apps,
        "Slop with contracts": [ROOT / f"examples/{n}.slop" for n in SCALARS],
        "Python with contracts": [ROOT / f"benchmarks/verified_python/{n}.py" for n in SCALARS],
    }


def measure(commit=None, *, encoders=None):
    encoders = encoders or counters()
    results = {}
    for name, paths in inputs(commit).items():
        files = {}
        for path in paths:
            relative = path.relative_to(ROOT).as_posix()
            data = git("show", f"{commit}:{relative}") if commit else path.read_bytes()
            text = data.decode("utf-8")
            files[relative] = [count(text) for count in encoders.values()]
        totals = [sum(row[i] for row in files.values()) for i in range(len(encoders))]
        results[name] = {"tokens": totals, "files": files}
    return results


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json", action="store_true", help="include per-file counts")
    parser.add_argument("--against", help="also count sources from a prior Git revision")
    tokenizer_options(parser)
    args = parser.parse_args()
    encoders = counters(args.extended, unigram=args.unigram)
    results = measure(encoders=encoders)
    report = {"encodings": list(encoders), "results": results}
    if args.against:
        try:
            commit = git("rev-parse", "--verify", "--end-of-options", args.against + "^{commit}").decode().strip()
            report.update(commit=commit, baseline=measure(commit, encoders=encoders))
        except subprocess.CalledProcessError:
            parser.error(f"cannot read benchmark sources at {args.against!r}")
    if args.json:
        print(json.dumps(report, indent=2))
    else:
        if args.against:
            print(f"Comparing {commit[:8]} -> workspace")
        for i, encoding in enumerate(encoders):
            print(encoding)
            for label, result in results.items():
                current = result["tokens"][i]
                if args.against:
                    old = report["baseline"][label]["tokens"][i]
                    change = f"{current/old-1:+.1%}" if old else ("new" if current else "unchanged")
                    print(f"  {label:23} {old:7,} -> {current:7,} ({change})")
                else:
                    print(f"  {label:23} {current:7,}")
