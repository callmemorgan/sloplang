"""Count the names, numbers, texts and marks in source text."""

from collections import Counter
import re

NAMES = """Token Name Number Text Symbol End Bad BadByte OpenText Counts names numbers texts marks
           word next scan src at start c""".split()
MARKS = b"(){}[],;:.+-*/=<>!&|"

CASES = {
    "nothing": b"",
    "blanks and comments": b" \t\r\n// one\n//",
    "every kind": b'let x1 = "hi" + 42;\n',
    "every mark": MARKS,
    "first and last of each range": b"a z A Z _ 0 9 a0z9_AZ 09:90/",
    "number then name": b"12ab 0x1F",
    "single slashes": b"a / b /* c */ d /",
    "comment ends with its line": b'a // "b\nc',
    "text holds a comment": b'"// no" x',
    "escaped quote and backslash": rb'"a\"b" "c\\" d',
    "empty texts": b'""""',
    "any byte in a text or comment": b'"\0\n\xff\\\xfe" // #\0\xff\n"\\\n"',
    "bad byte": b"n = ~3",
    "bad byte at the end": b"ab?",
    "at sign": b"@name",
    "single quotes": b"c = 'a'",
    "byte above ASCII": b"caf\xc3\xa9",
    "backslash outside a text": b"a \\n",
    "form feed is no blank": b"a\x0cb",
    "open text": b'a "bc',
    "quote at the end": b'x"',
    "backslash at the end": b'"ab\\',
    "escaped quote at the end": b'"ab\\"',
    "bad byte before an open text": b'` "ab',
    "bad byte inside an open text": b'1 "ab #',
}

TOKEN = re.compile(rb"""
    (?P<blank> [ \t\n\r] | //[^\n]* )
  | (?P<name> [A-Za-z_][A-Za-z0-9_]* )
  | (?P<number> [0-9]+ )
  | (?P<text> "(?: [^"\\] | \\. )*" )
  | (?P<mark> [%s] )
""" % re.escape(MARKS), re.VERBOSE | re.DOTALL)


def model(data):
    counts, at = Counter(), 0
    while at < len(data):
        token = TOKEN.match(data, at)
        if not token:
            return f"{'open text' if data[at] == ord('\"') else 'bad byte'} at {at}\n", 1
        counts[token.lastgroup] += 1
        at = token.end()
    return "{} {} {} {}\n".format(*(counts[kind] for kind in ("name", "number", "text", "mark"))), 0


PIECES = [b"a", b"Z9", b"_", b"0", b"19", b" ", b"\t", b"\r", b"\n", b'"', b"\\", b"/", b"//", b'"b"', b'"\\""', b"(", b":", b"|"]
# The bytes on both sides of every limit, and a few that belong nowhere.
EDGES = b"\0\x08\x0b\x0c\x0e\x1f !\"#%&'(/09:>?@AZ[\\]^_`az{}~\x7f\x80\xff"


def random_case(rng):
    pieces = rng.choices(PIECES, k=rng.randrange(12))
    if rng.random() < 0.5:
        pieces.insert(rng.randrange(len(pieces) + 1), bytes([rng.choice(EDGES)]))
    return b"".join(pieces)


WORDS = """count total index buffer reader result value next_item line width offset source node parent
           is_ready limit x y i state token left right name size flags MAX_ROWS row2""".split()
LINES = [
    "let {a} = {b}({c}, {n});",
    "if {a} < {n} && !{b}.{c} {{",
    "}} else {{",
    "}}",
    "{a}[{b} + {n}] = {c} * {n} - {b};",
    "{a} = {b}.{c}({a}, {n});  // {b} plus the {c}",
    "return {a} / {b};",
    "// Keep the {a} until the {b} is ready.",
    'print("{a} is {b}\\n", {c});',
    'fail("no \\"{a}\\" in this {b}");',
    "fn {a}({b}: {c}, {a}: u32) -> {b} {{",
    "",
]


def code(rng):
    for _ in range(14000):
        a, b, c = rng.choices(WORDS, k=3)
        line = rng.choice(LINES).format(a=a, b=b, c=c, n=rng.randrange(10 ** rng.randrange(1, 5)))
        yield "    " * rng.randrange(4) * bool(line) + line + "\n"


def workload(rng):
    return "".join(code(rng)).encode()


def failing_workload(rng):
    return workload(rng) + b'print("done);\n'
