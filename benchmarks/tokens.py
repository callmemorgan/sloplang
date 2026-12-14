"""Count complete, unmodified source files. Run make benchmark to exercise both sides first."""

import argparse
import json
from pathlib import Path

import tiktoken


ROOT = Path(__file__).resolve().parent.parent
SCALARS = ("advance", "gap", "mid", "transfer")
ENCODINGS = ("o200k_base", "cl100k_base")
RUNTIME = ("runtime.h", "input.h", "parser_runtime.h", "compiler_runtime.h", "compile_driver.c")


def inputs():
    return {
        "Slop compiler": sorted((ROOT / "compiler").glob("*.slop")),
        "Python compiler": [ROOT / "benchmarks/python/slopc.py"],
        "Native C support": [ROOT / "bootstrap" / f for f in RUNTIME],
        "Slop with contracts": [ROOT / f"examples/{n}.slop" for n in SCALARS],
        "Python with contracts": [ROOT / f"benchmarks/verified_python/{n}.py" for n in SCALARS],
    }


def measure():
    encoders = [tiktoken.get_encoding(name) for name in ENCODINGS]
    results = {}
    for name, paths in inputs().items():
        files = {}
        for path in paths:
            source = path.read_bytes().decode("utf-8")
            files[str(path.relative_to(ROOT))] = [len(e.encode_ordinary(source)) for e in encoders]
        results[name] = {"tokens": list(map(sum, zip(*files.values()))), "files": files}
    return results


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json", action="store_true", help="include per-file counts")
    args = parser.parse_args()
    results = measure()
    if args.json:
        print(json.dumps({"encodings": ENCODINGS, "results": results}, indent=2))
    else:
        print(f"{'Source':25}", *(f"{n:>12}" for n in ENCODINGS))
        for label, result in results.items():
            print(f"{label:25}", *(f"{n:12,}" for n in result["tokens"]))
