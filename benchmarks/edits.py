"""Measure the source a model would see when replacing one function.

Each request starts cold. All three paths return the existing body verbatim to
control for completion length. No task prompt, retries or metadata are counted.
"""

import argparse
import json
from itertools import accumulate
from pathlib import Path
from statistics import median

from bootstrap.sources import compiler_files
from tools.focus import Program
from tools.impact import control_flags

from .encodings import counters, tokenizer_options


def examples(program):
    """Yield each compiler function and its containing file using parser byte offsets."""
    files = {p.name: p.read_bytes() for p in compiler_files()}
    if b"".join(files.values()) != program.data:
        raise ValueError("compiler sources changed during measurement")
    ends = list(zip(files, accumulate(map(len, files.values()))))
    sources = {path: data.decode() for path, data in files.items()}
    for name in program.names():
        definition = program.function(name)
        path = next(path for path, end in ends if definition.start < end)
        yield name, path, sources[path]


def measure(check=False, extended=False, *, unigram=False, entries=None, root=None):
    samples, files = {}, {}
    for entry in dict.fromkeys(entries or (None,)):
        program = Program.load(entry, root=root)
        if check and entry is not None:
            program.flags.extend(control_flags(program))
        if entry is None:
            requests = examples(program)
        else:
            source = program.data.decode()
            requests = ((name, str(entry), source) for name in program.names())
        for name, path, text in requests:
            files[path] = text
            full = program.context(name)
            compact = program.context(name, compact=True)
            body = program.body(name)
            if check:
                definition = program.function(name).definition(program.data) + "\n"
                if not all(context.endswith(definition) for context in (full, compact)):
                    raise ValueError(f"incomplete context for {path} {name}")
                program.check(name, body, against=program.revision(name))
            key = name if entry is None else f"{entry}::{name}"
            samples[key] = path, full, compact, body

    results = {}
    for encoding, tokens in counters(extended, unigram=unigram).items():
        sizes = {name: tokens(data) for name, data in files.items()}
        rows = {name: {"file": path, "whole": sizes[path], "focus": tokens(full),
                       "compact": tokens(compact), "body": tokens(body)}
                for name, (path, full, compact, body) in samples.items()}
        if not rows:
            raise ValueError("no functions to measure")
        results[encoding] = {
            "median_file": median(r["whole"] for r in rows.values()),
            "median_focus": median(r["focus"] for r in rows.values()),
            "median_compact": median(r["compact"] for r in rows.values()),
            "file_plus_body": sum(r["whole"] + r["body"] for r in rows.values()),
            "focus_plus_body": sum(r["focus"] + r["body"] for r in rows.values()),
            "compact_plus_body": sum(r["compact"] + r["body"] for r in rows.values()),
            "functions": rows,
        }
    return results


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="submit each body back to the native compiler")
    parser.add_argument("--json", action="store_true", help="show counts for every declaration")
    tokenizer_options(parser)
    parser.add_argument("--files", nargs="+", type=Path, help="ordinary entry files instead of the compiler")
    parser.add_argument("--root", type=Path, help="module root for --files (default: each file's parent)")
    args = parser.parse_args()
    if args.root is not None and not args.files:
        parser.error("--root requires --files")
    try:
        results = measure(args.check, args.extended, unigram=args.unigram, entries=args.files, root=args.root)
    except (OSError, ValueError) as error:
        parser.error(str(error))
    if args.json:
        print(json.dumps(results, indent=2))
    else:
        print("Whole file -> Focus -> compact Focus. One cold request per function, same body returned.")
        for encoding, result in results.items():
            count = len(result["functions"])
            full, focused = result["file_plus_body"], result["focus_plus_body"]
            short = result["compact_plus_body"]
            print(f"{encoding} ({count} functions)   median input {result['median_file']:,} -> "
                  f"{result['median_focus']:,} -> {result['median_compact']:,}   "
                  f"total including bodies {full:,} -> {focused:,} -> {short:,} "
                  f"({short/focused-1:+.1%} vs Focus)")
