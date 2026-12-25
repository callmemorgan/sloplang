"""Split Slop, Rust and Dafny source into tokens. Used to find escape hatches, so refuse when in doubt."""
import re
from typing import NamedTuple


class Token(NamedTuple):
    kind: str   # word, number, string, char, comment, space, op
    text: str
    start: int
    line: int


class LexError(Exception):
    pass


WORD = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
DAFNY_WORD = re.compile(r"[A-Za-z_][A-Za-z0-9_'?]*")
NUMBER = re.compile(r"[0-9][A-Za-z0-9_]*(?:\.[0-9][A-Za-z0-9_]*)?")
SPACE = re.compile(r"[ \t\r\n]+")
STRING = re.compile(r'"(?:[^"\\]|\\.)*"', re.S)
SLOP_STRING = re.compile(r'"(?:[^"\\\n]|\\[^\n])*"')
DAFNY_STRING = re.compile(r'"(?:[^"\\\n]|\\[^\n])*"')
RUST_RAW = re.compile(r'(?:b|c)?r(#*)"')
RUST_CHAR = re.compile(r"b?'(?:[^'\\\n]|\\(?:x[0-9A-Fa-f]{2}|u\{[0-9A-Fa-f_]+\}|[^\n]))'")
DAFNY_CHAR = re.compile(r"'(?:[^'\\\n]|\\(?:[uU]\{[0-9A-Fa-f_]+\}|u[0-9A-Fa-f]{4}|[^\n]))'")


def nested_comment(text, start):
    depth, at = 1, start + 2
    while depth:
        close = text.find("*/", at)
        if close < 0:
            raise LexError("a comment never ends")
        inner = text.find("/*", at, close)
        if inner >= 0:
            depth, at = depth + 1, inner + 2
        else:
            depth, at = depth - 1, close + 2
    return at


def normalize(text):
    """One kind of line break, so that every tool sees the same lines as this lexer."""
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    bad = re.search(r"[\x00-\x08\x0b-\x1f\x7f]", text)
    if bad:
        raise LexError(f"control character {ord(bad[0])} in the source")
    return text


def tokens(text, language):
    rust, dafny = language in ("verus", "rust"), language == "dafny"
    out, at, line = [], 0, 1
    word = DAFNY_WORD if dafny else WORD
    while at < len(text):
        c = text[at]
        kind = "op"
        end = at + 1
        if c in " \t\n":
            kind, end = "space", SPACE.match(text, at).end()
        elif text.startswith("//", at):
            found = text.find("\n", at)
            kind, end = "comment", len(text) if found < 0 else found
        elif (rust or dafny) and text.startswith("/*", at):
            kind, end = "comment", nested_comment(text, at)
        elif rust and (raw := RUST_RAW.match(text, at)):
            close = text.find('"' + raw[1], raw.end())
            if close < 0:
                raise LexError("a string never ends")
            kind, end = "string", close + 1 + len(raw[1])
        elif rust and text.startswith("r#", at) and WORD.match(text, at + 2):
            kind, end = "word", WORD.match(text, at + 2).end()
        elif rust and (c == "'" or text.startswith("b'", at)):
            if found := RUST_CHAR.match(text, at):
                kind, end = "char", found.end()
            elif c == "'" and (found := WORD.match(text, at + 1)):
                kind, end = "char", found.end()     # a lifetime or a label
            else:
                raise LexError("a character literal never ends")
        elif c == '"' or (rust and c in "bc" and text.startswith('"', at + 1)):
            pattern = STRING if rust else DAFNY_STRING if dafny else SLOP_STRING
            found = pattern.match(text, at if c == '"' else at + 1)
            if not found:
                raise LexError("a string never ends")
            kind, end = "string", found.end()
        elif dafny and text.startswith('@"', at):
            end = at + 2
            while True:
                end = text.find('"', end)
                if end < 0:
                    raise LexError("a string never ends")
                if not text.startswith('""', end):
                    break
                end += 2
            kind, end = "string", end + 1
        elif dafny and c == "'":
            found = DAFNY_CHAR.match(text, at)
            if not found:
                raise LexError("a character literal never ends")
            kind, end = "char", found.end()
        elif found := word.match(text, at):
            kind, end = "word", found.end()
        elif c.isdigit() and c.isascii():
            kind, end = "number", NUMBER.match(text, at).end()
        elif not c.isascii():
            raise LexError(f"write {c!r} (U+{ord(c):04X}) in ASCII. Only comments and strings can hold other characters")
        body = text[at:end]
        out.append(Token(kind, body.removeprefix("r#") if kind == "word" else body, at, line))
        line += body.count("\n")
        at = end
    return out


def blank_comments(text, parts):
    """The compiler never sees what this lexer took for a comment."""
    out = []
    for part in parts:
        if part.kind == "comment":
            out.append(re.sub(r"[^\n]", " ", text[part.start:part.start + len(part.text)]))
        else:
            end = part.start + len(part.text) + (2 if text.startswith("r#", part.start) and part.kind == "word" else 0)
            out.append(text[part.start:end])
    return "".join(out)


def code(parts):
    return [p for p in parts if p.kind not in ("space", "comment")]
