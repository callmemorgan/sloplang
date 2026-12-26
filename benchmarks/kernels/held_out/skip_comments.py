"""brackets skips line comments and block comments, and reports a block comment that never ends."""

import re

from ..brackets.cases import CLOSED, OPENED, PAIRS

KERNEL = "brackets"

TASK = """
Skip comments. In our config files, brackets and quotes inside them cause false errors.

A line comment starts with `//` and ends at the next newline or the end of the input. A block comment starts with `/*` and ends with the first `*/` after that, possibly on a later line. So `/*/` hasn't ended yet, and `/**/` is complete. The slash that ends a block comment can't start another comment. Nothing else has a meaning inside a comment: no bracket, quote, backslash or start of another comment.

Quoted text works as before, so `//` and `/*` in it are just text. A slash without a slash or star right after it is ordinary. Empty input still gives `0`.

If a block comment never ends, print `open comment at ` and the position of its first slash, counted in bytes from 0, with exit status 1. This error wins over brackets left open, as open text does. Otherwise the first problem in the input is reported, as before.
"""

SOLUTION = {
    "slop": r'''
<<<<<<<
type Bad = Mismatch(usize) | TooDeep(usize) | OpenBracket(usize) | OpenText(usize)
=======
type Bad = Mismatch(usize) | TooDeep(usize) | OpenBracket(usize) | OpenText(usize) | OpenComment(usize)
>>>>>>>
<<<<<<<
// Find the greatest depth. The stack keeps two bits for each open bracket.
=======
// Find the last byte of the comment that starts at src[start], or the end of src if a line comment has no newline.
fn comment_end(src:Bytes,start:usize)->Result[usize,Bad] !{} = {
  if src[start+1]==47 { return Ok(find_byte(src,start,10)) }
  let mut i=start+2
  while i+1<src.len decreases src.len-i {
    if src[i]==42 && src[i+1]==47 { return Ok(i+1) }
    i=i+1
  }
  Err(OpenComment(start))
}

// Find the greatest depth outside text and comments. The stack keeps two bits for each open bracket.
>>>>>>>
<<<<<<<
  while i<src.len decreases src.len-i {
    let c=src[i]
    if c==34 { i=closing(src,i)? }
=======
  while i<src.len decreases src.len+1-i {
    let c=src[i]
    if c==34 { i=closing(src,i)? }
    else if starts_with(src,i,"//") || starts_with(src,i,"/*") { i=comment_end(src,i)? }
>>>>>>>
<<<<<<<
    OpenText(at) => fail("open text",at)
=======
    OpenText(at) => fail("open text",at),
    OpenComment(at) => fail("open comment",at)
>>>>>>>
''',
}

CASES = {
    "line comment": b"[1, // one (\n 2]\n",
    "line comment at the end of the input": b"[1] // done :-)",
    "line comment without anything after it": b"[]//",
    "closer after a line comment": b"[ // ]\n]",
    "block comment": b"[1, /* ( */ 2]\n",
    "block comment across lines": b"{ /* one }\n two }\n */ [] }\n",
    "quote in a line comment": b"[ // don\"t\n]",
    "quote in a block comment": b'[ /* 5" */ ]',
    "backslash at the end of a line comment": b"// a \\\n(",
    "backslash before the end of a block comment": rb"/* \*/ [[]]",
    "line comment in a block comment": b"/* // */ [",
    "block comment in a line comment": b"// /*\n[()]",
    "block comments do not nest": b"/* /* */ ] */",
    "shortest block comment": b"[/**/]",
    "slash, star, slash is still open": b"[(/*/)]",
    "slash, star, slash and an end": b"[/*/ ( */]",
    "stars before the end": b"/*** ( ***/ {} /** } **/",
    "the last slash starts nothing": b"[/* a *//]\n]",
    "comment signs in text": b'["// (", "/* ["] ()',
    "single slashes, and comments after a star and a backslash": b"[1 / 2, a/b] / (*) [ */* ] */ \\// ]\n] /",
    "open comment after open brackets": b"{[ /* ]}\n",
    "open comment ends with a star": b"() /* *",
    "a mismatch comes before an open comment": b"(] /* a",
    "33 levels, one of them in a comment": OPENED + b"/*(*/" + CLOSED,
    "too deep after a comment": b"// [\n" + OPENED + b"[ /*",
}

# One piece of the input: text, a comment, a sign that opens text or a comment without an end, or any other byte.
PIECE = re.compile(rb'(?P<skip>"(?:[^"\\]|\\.)*"|//[^\n]*|/\*.*?\*/)|(?P<text>")|(?P<comment>/\*)|(?P<byte>.)', re.DOTALL)


def model(data):
    opened, deepest = [], 0
    for piece in PIECE.finditer(data):
        kind, at = piece.lastgroup, piece.start()
        if kind in ("text", "comment"):
            return f"open {kind} at {at}\n", 1
        c = data[at]
        if kind == "byte" and c in PAIRS.values():
            if len(opened) == 32:
                return f"too deep at {at}\n", 1
            opened.append(c)
            deepest = max(deepest, len(opened))
        elif kind == "byte" and c in PAIRS and (not opened or opened.pop() != PAIRS[c]):
            return f"mismatch at {at}\n", 1
    return (f"{len(opened)} left open\n", 1) if opened else (f"{deepest}\n", 0)


def random_case(rng):
    pieces = [b"// (\n", b"// ]\"\n", b"//\n", b"/* [ */", b'/*"*/', b"/**/", b"/*/ } */", b"/* // */", b"/* \n)*/", b'"//"', b'"/* \\""', b"/", b"*", b" a", b"\n", b"()"]
    opened = rng.choices(b"([{", k=rng.choice([31, 32, 33, 33]) if rng.random() < 0.28 else rng.randrange(5))
    closed = [c + (1 if c == ord("(") else 2) for c in reversed(opened)]
    parts = [bytes([c]) for c in opened + closed]
    for _ in range(rng.randrange(1, 6)):
        parts.insert(rng.randint(0, len(parts)), rng.choice(pieces))
    if rng.random() < 0.65:
        parts.insert(rng.randint(0, len(parts)), rng.choice([b"/*", b"/*/", b"/* *", b'"', b'"', b'"\\"', b"]", b"(", b"(", b"//"]))
    return b"".join(parts)
