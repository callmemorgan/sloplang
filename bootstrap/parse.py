"""Parse a Slop file with the native tokenizer and parser, or check their rebuild."""

import argparse
import json
from pathlib import Path
import re
import subprocess
import sys

from lark import Token, Tree, UnexpectedInput

from .lex import build
from .seed import PARSER, SOURCE, check, emit_c


PARSER_SOURCE = SOURCE.with_name("parser.slop")


def front_end_source():
    """Join only the tokenizer and parser, preserving their byte offsets."""
    return "\n".join(path.read_bytes().decode() for path in (SOURCE, PARSER_SOURCE))


class ParseError(Exception):
    def __init__(self, category, start, end, message, data):
        lines = re.split(rb"\r\n?|\n", data[:start])
        self.diagnostic = {
            "error": category, "start": start, "end": end,
            "line": len(lines), "column": len(lines[-1]) + 1,
        }
        if category == "syntax":
            self.diagnostic.update(expected=message, found=data[start:end].decode() if end > start else "EOF")
        else:
            self.diagnostic["detail"] = message
        super().__init__(self.diagnostic)


def parse(exe, data):
    try:
        data.decode("utf-8")
    except UnicodeDecodeError as error:
        raise ParseError("lexical", error.start, error.end, "invalid UTF-8", data) from error

    result = subprocess.run([exe], input=data, capture_output=True)
    if result.returncode == 1:
        category, start, end, message = result.stderr.decode().rstrip("\n").split(" ", 3)
        raise ParseError(category, int(start), int(end), message, data)
    if result.returncode:
        raise RuntimeError(result.stderr.decode().strip() or f"parser exited {result.returncode}")

    # Slop chose every reduction. Repackage its postorder stream in the same
    # tree representation the existing C emitter accepts. No parsing here.
    stack = []
    for row in result.stdout.splitlines():
        event, lo, hi, count, name = row.decode("ascii").split()
        start, end, n = int(lo), int(hi), int(count)
        if event == "L":
            stack.append(Token(name, data[start:end].decode(), start_pos=start, end_pos=end))
        else:
            check(event == "N" and 0 <= n <= len(stack), "malformed parser output")
            first = len(stack) - n
            tree = Tree(name, stack[first:])
            tree.meta.start_pos, tree.meta.end_pos = start, end
            stack[first:] = [tree]
    check(len(stack) == 1 and stack[0].data == "start", "missing root node")
    return stack[0]


def as_json(node):
    if isinstance(node, Token):
        return {"kind": node.type, "text": str(node), "start": node.start_pos, "end": node.end_pos}
    return {"kind": node.data, "start": node.meta.start_pos, "end": node.meta.end_pos,
            "children": [as_json(child) for child in node.children]}


def self_check(exe, source, reference, original):
    data = SOURCE.read_bytes()
    tokenizer = parse(exe, data)
    seed = PARSER.parse(data.decode())
    check(tokenizer == seed, "tokenizer trees differ")
    check(emit_c(tokenizer) == emit_c(seed), "tokenizer C differs")
    actual = parse(exe, source.encode())
    check(actual == reference, "front-end trees differ")
    check(emit_c(actual, parser=True) == original, "front-end C differs")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("file", type=Path, nargs="?", help="UTF-8 source, default stdin")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--check", action="store_true", help="parse and rebuild both compiler sources")
    mode.add_argument("--emit-c", action="store_true", help="write the standalone parser as C11")
    args = parser.parse_args()
    if args.file and (args.check or args.emit_c):
        parser.error("--check and --emit-c operate on the tokenizer and parser")
    source = front_end_source()
    reference = PARSER.parse(source)
    original = emit_c(reference, parser=True)
    if args.emit_c:
        sys.stdout.write(original)
        return 0

    with build(original) as exe:
        if args.check:
            self_check(exe, source, reference, original)
            print("Slop and Lark produced identical trees and C for the tokenizer and parser sources.")
            return 0
        data = args.file.read_bytes() if args.file else sys.stdin.buffer.read()
        try:
            print(json.dumps(as_json(parse(exe, data))))
        except ParseError as error:
            print(json.dumps(error.diagnostic), file=sys.stderr)
            return 1
        except RecursionError:
            print(json.dumps({"error": "limit", "detail": "tree depth"}), file=sys.stderr)
            return 1
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, ValueError, RuntimeError, UnexpectedInput, subprocess.CalledProcessError) as error:
        sys.exit(f"slop-parse: {error}")
