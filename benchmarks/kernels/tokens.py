"""Count the source tokens of each kernel. Two separate measures, never added together.

Whole source: each complete program as written, including imports, input and
output. This shows what a finished file costs, libraries and all.

Language only: just the kernel's types and functions, without imports. All four
versions use the same algorithm, names and comments, so what remains is how each
language says the same thing. The second count also drops indentation and
optional spaces, because formatters differ. With --check those versions are
built and run as well.

Editing costs are a third measure. See edits.py.
"""

import argparse
import json
from pathlib import Path
import re
import subprocess
import tempfile

from benchmarks.encodings import counters, tokenizer_options
from .suite import BUILD, HERE, LANGUAGES, MARKER, inputs, names, program, split


# A string, a character, a comment, a word or number, a run of spaces, or one other symbol.
# A Rust lifetime starts like a character but has no closing quote.
PIECES = re.compile(r'''"(?:\\.|[^"\\])*"|'(?:\\.[^']*|[^'\\])'|//[^\n]*|[A-Za-z0-9_]+|[ \t]+|\n|.''')
IMPORT = {
    "slop": re.compile(r"use .*\n"),
    "rs": re.compile(r"use .*\n"),
    "cpp": re.compile(r"#include .*\n"),
    "go": re.compile(r"package main\n|import \"[^\"]*\"\n|import \((?:.|\n)*?\n\)\n"),
}
# Joining two of these could make another operator, as in `a - -b`.
SYMBOLS = set("+-*/%&|^<>=!~?:.")
# Here a word right after a quoted literal would become its suffix, as in `b'/' if`.
SUFFIXES = {"rs", "cpp"}


def without_imports(kernel, language):
    """Drop the imports and the blank lines that they leave at the start."""
    lines, rest = [], kernel
    while rest:
        found = IMPORT[language].match(rest)
        if found:
            rest = rest[found.end():]
            continue
        line, _, rest = rest.partition("\n")
        lines.append(line + "\n")
    return "".join(lines).lstrip("\n")


def without_layout(source, language):
    """Drop blank lines, indentation and every space that the language does not need."""
    kept = []
    for line in source.splitlines():
        pieces = PIECES.findall(line.strip())
        text = ""
        for i, piece in enumerate(pieces):
            if not piece.isspace():
                text += piece
                continue
            before, after = pieces[i - 1][-1], pieces[i + 1][0]
            word = after.isalnum() or after == "_"
            word = word and (before.isalnum() or before == "_" or before in "'\"" and language in SUFFIXES)
            if word or before in SYMBOLS and after in SYMBOLS:
                text += " "
        if text:
            kept.append(text + "\n")
    return "".join(kept)


def current(name, language):
    return (HERE / name / f"kernel.{language}").read_text()


def versions(name, read=current):
    """Return the text behind each measure, by language."""
    result = {}
    for language in LANGUAGES:
        source = read(name, language)
        kernel = without_imports(split(source)[0], language)
        result[language] = {"whole": source, "kernel": kernel, "kernel_without_layout": without_layout(kernel, language)}
    return result


def check(name, count=20):
    """Prove that the text without layout is still the same program."""
    BUILD.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=BUILD) as work:
        folder = Path(work) / name
        folder.mkdir()
        for language, texts in versions(name).items():
            source = texts["whole"].replace(texts["kernel"].rstrip("\n"), texts["kernel_without_layout"].rstrip("\n"))
            if texts["kernel_without_layout"].rstrip("\n") not in source or MARKER not in source:
                raise AssertionError(f"{name}, {language}: cannot put the kernel back")
            (folder / f"kernel.{language}").write_text(source)
        for kind in ("slop", "rust", "cpp", "go"):
            path = program(name, kind, folder)
            for label, data, (text, status) in inputs(name, count):
                done = subprocess.run([path], input=data, capture_output=True, timeout=60)
                if (done.stdout, done.returncode) != (text.encode(), status):
                    raise AssertionError(f"{name}, {kind} without layout: wrong answer for {label}")


def measure(chosen, encoders, read=current):
    """Return tokens as measure -> encoding -> kernel -> language."""
    result = {}
    for name in chosen:
        for language, texts in versions(name, read).items():
            for label, text in texts.items():
                for encoding, count in encoders.items():
                    result.setdefault(label, {}).setdefault(encoding, {}).setdefault(name, {})[language] = count(text)
    return result


def totals(rows):
    return {language: sum(row[language] for row in rows.values()) for language in LANGUAGES}


def show(title, table, detail):
    print(f"\n{title}")
    for encoding, rows in table.items():
        total = totals(rows)
        print(f"  {encoding:26}" + "".join(
            f"{LANGUAGES[l]:>7}{n:7,}" + (f" ({n / total['slop']:.2f}x)" if l != "slop" else "") for l, n in total.items()))
        if detail and encoding == "o200k_base":
            for name, row in rows.items():
                print(f"    {name:24}" + "".join(f"{LANGUAGES[l]:>7}{n:7,}" for l, n in row.items()))


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("kernels", nargs="*", help="kernels to count (default: all)")
    parser.add_argument("--check", action="store_true", help="build and run the versions without layout")
    parser.add_argument("--json", action="store_true")
    tokenizer_options(parser)
    args = parser.parse_args()
    chosen = args.kernels or names()
    if args.check:
        for name in chosen:
            check(name)
    result = measure(chosen, counters(args.extended, unigram=args.unigram))
    if args.json:
        print(json.dumps(result, indent=2))
        return
    print(f"{len(chosen)} kernels. A ratio above 1 means more tokens than Slop.")
    show("Whole source: complete programs as written", result["whole"], True)
    show("Language only: types and functions, matched names and comments", result["kernel"], True)
    show("Language only, without indentation and optional spaces", result["kernel_without_layout"], False)


if __name__ == "__main__":
    main()
