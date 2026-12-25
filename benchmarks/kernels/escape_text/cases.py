"""Escape text for a JSON string without holding more bytes than the limit."""

from itertools import accumulate

NAMES = "Full classify escape text buffer limit c kind size at digits".split()
ESCAPES = {chr(c): rf"\u{c:04x}" for c in range(32)} | {
    '"': r"\"", "\\": r"\\", "\n": r"\n", "\t": r"\t", "\r": r"\r"}
ASCII = "".join(map(chr, range(128)))
WORDS = """the a and then we it of server request reply file line user cache disk error read wrote closed opened
after before without second minute slowly again nothing something café naïve 12 404 7.5 (maybe), done. why? yes!""".split()


def case(limit, text):
    return f"{limit}\n{text}".encode()


def pieces(text):
    """Give the output for each byte. Latin-1 turns every byte into one character."""
    return [ESCAPES.get(c, c) for c in text.decode("latin-1")]


CASES = {
    "nothing": case(0, ""),
    "nothing with room": case(5, ""),
    "plain fits exactly": case(11, "hello world"),
    "plain one byte short": case(10, "hello world"),
    "no room at all": case(0, "a"),
    "short escapes": case(100, 'say "hi"\\\n\tand\r'),
    "long escapes": case(100, "\0\x01\x08\x0b\x0c\x0e\x0f\x10\x1f"),
    "copied unchanged": case(100, "'/ \x7f\x80é日😀"),
    "starts with newlines": case(100, "\n\nx"),
    # Five bytes grow to two, and 29 grow to six.
    "every ASCII byte fits exactly": case(94 + 5 * 2 + 29 * 6, ASCII),
    "every ASCII byte one short": case(94 + 5 * 2 + 29 * 6 - 1, ASCII),
    "short escape fits exactly": case(4, 'ab"'),
    "short escape one byte short": case(3, 'ab"'),
    "long escape fits exactly": case(7, "a\x1b"),
    "long escape one byte short": case(6, "a\x1b"),
    "a later byte would fit": case(5, "abc\x01de"),
    "full after an escape": case(6, "\x01b"),
    "invalid UTF-8 counts bytes": b"3\n\xff\xfe\xc3\x80",
    "largest limit": case(2**63 - 1, 'a"b'),
}


def model(data):
    limit, text = data.split(b"\n", 1)
    escaped = pieces(text)
    for at, size in enumerate(accumulate(map(len, escaped))):
        if size > int(limit):
            return f"full at {at}\n", 1
    return "".join(escaped).encode("latin-1").decode() + "\n", 0


def random_case(rng):
    letters = ["a", " ", "\x7f", "é", '"', "\\", "\n", "\t", "\r", "\x1f", chr(rng.randrange(32)), rng.choice(ASCII)]
    text = "".join(rng.choices(letters, k=rng.randrange(20)))
    size = sum(map(len, pieces(text.encode())))
    return case(rng.choice([size, max(size - 1, 0), rng.randrange(size + 9)]), text)


def line(rng):
    words = rng.choices(WORDS, k=rng.randrange(4, 14))
    kind = rng.random()
    if kind < 0.2:
        words[1:3] = [f'"{words[1]} {words[2]}"']
    elif kind < 0.27:
        words.append("C:\\logs\\" + "\\".join(rng.choices(["old", "new", "app"], k=2)))
    elif kind < 0.4:
        words[0] = f"\t{words[0]}"
    elif kind < 0.41:
        words[0] = f"\x1b[31m{words[0]}\x1b[0m"
    return " ".join(words) + rng.choices(["\n", "\r\n"], [9, 1])[0]


def prose(rng):
    text = "".join(line(rng) for _ in range(7000))
    return text, sum(map(len, pieces(text.encode())))


def workload(rng):
    text, size = prose(rng)
    return case(2 * size, text)


def failing_workload(rng):
    text, size = prose(rng)
    return case(size - 10, text)
