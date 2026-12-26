"""Build the Slop tokenizer, dump its tokens or run the self-tokenization check."""

import argparse
from contextlib import contextmanager
from dataclasses import asdict, dataclass
from itertools import accumulate
import json
import os
from pathlib import Path
import shlex
import subprocess
import sys
import tempfile

from lark import Token as Terminal, UnexpectedInput

from .seed import PARSER, SOURCE, check, emit_c


TRIVIA = {"Space", "Comment", "Newline"}
ERRORS = {"Invalid", "BadEscape", "UnclosedString"}


@dataclass(frozen=True)
class Token:
    kind: str
    text: str
    start: int
    end: int
    line: int
    column: int


@contextmanager
def build(c_source):
    with tempfile.TemporaryDirectory() as tmp:
        exe = Path(tmp) / "slop-lex"
        cc = shlex.split(os.environ.get("CC", "cc"))
        # Successful builds must leave stderr free for the JSON diagnostic.
        try:
            subprocess.run([*cc, "-std=c11", "-O2", "-Wall", "-Wextra", "-x", "c",
                            "-", "-o", exe], text=True, input=c_source, stderr=subprocess.PIPE, check=True)
        except subprocess.CalledProcessError as error:
            sys.stderr.write(error.stderr)
            raise
        yield exe


def scan(exe, source):
    data = source.encode("utf-8")
    output = subprocess.run([exe], input=data, stdout=subprocess.PIPE, check=True).stdout
    start, line, line_start = 0, 1, 0
    for row in output.splitlines():
        name, offset = row.split()
        kind, end = name.decode("ascii"), int(offset)
        yield Token(kind, data[start:end].decode("utf-8"), start, end, line, start - line_start + 1)
        if kind == "Newline":
            line, line_start = line + 1, end
        start = end


# Map already-delimited tokens onto the seed grammar without lexing their text again.
LITERALS = {t.pattern.value: t.name for t in PARSER.terminals if t.pattern.type == "str"}
KINDS = {"Name": "NAME", "Integer": "NUMBER", "StringLit": "STRING"}


def terminal(token):
    kind = KINDS.get(token.kind)
    if token.kind == "Operator" and token.text in ("==", "!=", "<", ">", "<=", ">="):
        kind = "CMP"
    elif token.kind in ("Operator", "Punct", "Keyword"):
        kind = LITERALS.get(token.text)
    check(kind, f"unsupported seed token {token!r}")
    return Terminal(kind, token.text, start_pos=token.start, end_pos=token.end,
                    line=token.line, column=token.column)


def rebuild(tokens):
    parser = PARSER.parse_interactive()
    for token in tokens:
        if token.kind not in TRIVIA and token.kind != "Eof":
            parser.feed_token(terminal(token))
    return emit_c(parser.feed_eof())


def self_check(exe, source, original):
    tokens = list(scan(exe, source))
    check(tokens[-1].kind == "Eof" and "".join(t.text for t in tokens) == source,
          "source did not round-trip")
    actual = [terminal(t) for t in tokens if t.kind not in TRIVIA and t.kind != "Eof"]
    expected = list(PARSER.lex(source))
    # Lark offsets count characters. Slop offsets count bytes.
    pos = list(accumulate((len(c.encode("utf-8")) for c in source), initial=0))
    check(len(actual) == len(expected), "token counts differ")
    for a, e in zip(actual, expected):
        check((a.type, a.value, a.start_pos, a.end_pos) ==
              (e.type, e.value, pos[e.start_pos], pos[e.end_pos]),
              f"lexer disagreement at byte {a.start_pos}: {a!r} vs {e!r}")
    check(rebuild(tokens) == original, "generated C changed after re-tokenization")
    return len(actual)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("file", nargs="?", type=Path, help="UTF-8 source, default stdin")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--check", action="store_true", help="rebuild using Slop tokens")
    mode.add_argument("--emit-c", action="store_true", help="write the C11 tokenizer to stdout")
    args = parser.parse_args()
    if args.file and (args.emit_c or args.check):
        parser.error("--check and --emit-c work on the tokenizer itself")
    source = SOURCE.read_bytes().decode("utf-8")
    original = emit_c(PARSER.parse(source))
    if args.emit_c:
        sys.stdout.write(original)
        return 0

    with build(original) as exe:
        if args.check:
            count = self_check(exe, source, original)
            print(f"{count} significant tokens agree with the seed lexer. Rebuilt C is identical.")
            return 0

        data = args.file.read_bytes() if args.file else sys.stdin.buffer.read()
        try:
            text = data.decode("utf-8")
        except UnicodeDecodeError as error:
            print(json.dumps({"error": "invalid UTF-8", "start": error.start}), file=sys.stderr)
            return 1
        failed = False
        for token in scan(exe, text):
            print(json.dumps(asdict(token), ensure_ascii=False))
            if token.kind in ERRORS:
                failed = True
        return int(failed)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (OSError, ValueError, UnexpectedInput, subprocess.CalledProcessError) as error:
        sys.exit(f"slop-lex: {error}")
