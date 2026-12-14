"""Measure the source a model would see when replacing one compiler function.

Each request starts cold. Both paths return the existing body verbatim to
control for completion length. No task prompt, retries or metadata are counted.
"""

import argparse
from itertools import accumulate
import json
from statistics import median

from bootstrap.sources import compiler_files
from tools.focus import Program
from .encodings import counters


def examples(program):
    """Yield each compiler function and its containing file using parser byte offsets."""
    files = {p.name: p.read_bytes() for p in compiler_files()}
    if b"".join(files.values()) != program.data:
        raise ValueError("compiler sources changed during measurement")
    ends = list(zip(files, accumulate(map(len, files.values()))))
    for name in program.names():
        definition = program.function(name)
        path = next(path for path, end in ends if definition.start < end)
        yield name, path, files[path].decode()


def measure(check=False, extended=False):
    program = Program.load()
    samples, files = {}, {}
    for name, path, text in examples(program):
        files[path] = text
        context = program.context(name)
        body = program.body(name)
        if check:
            program.check(name, body, against=program.revision(name))
        samples[name] = (path, context, body)

    results = {}
    for encoding, tokens in counters(extended).items():
        sizes = {name: tokens(data) for name, data in files.items()}
        rows = {name: {"file": path, "whole": sizes[path], "focus": tokens(context), "body": tokens(body)}
                for name, (path, context, body) in samples.items()}
        results[encoding] = {
            "median_file": median(r["whole"] for r in rows.values()),
            "median_focus": median(r["focus"] for r in rows.values()),
            "file_plus_body": sum(r["whole"] + r["body"] for r in rows.values()),
            "focus_plus_body": sum(r["focus"] + r["body"] for r in rows.values()),
            "functions": rows,
        }
    return results


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="submit each body back to the native compiler")
    parser.add_argument("--json", action="store_true", help="show counts for every declaration")
    parser.add_argument("--extended", action="store_true", help="also use four pinned external tokenizers")
    args = parser.parse_args()
    results = measure(args.check, args.extended)
    if args.json:
        print(json.dumps(results, indent=2))
    else:
        print("One cold request per compiler function, same body returned in each case")
        for encoding, result in results.items():
            count = len(result["functions"])
            full, focused = result["file_plus_body"], result["focus_plus_body"]
            print(f"{encoding} ({count} functions)   median input {result['median_file']:,} -> "
                  f"{result['median_focus']:,}   total including bodies {full:,} -> "
                  f"{focused:,} ({focused/full-1:+.1%})")
