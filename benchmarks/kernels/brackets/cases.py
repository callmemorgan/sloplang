"""Check that brackets nest correctly outside quoted text and report the greatest depth."""

import json
import re

NAMES = "Bad Mismatch TooDeep OpenBracket OpenText pair closing depth src start stack level deepest i c".split()
PAIRS = dict(zip(b")]}", b"([{"))
OPENED = b"([{" * 10 + b"(["
CLOSED = b"])" + b"}])" * 10

CASES = {
    "nothing": b"",
    "no brackets": b"plain text, no brackets\n",
    "each kind": b"()[]{}",
    "nested": b"{[(x)], y, [{}]}\n",
    "deepest part comes early": b"[[[1]]] [2]",
    "brackets in text": b'["(", "]]", "{"]',
    "escaped quote": rb'["a\"]", 1]',
    "escaped backslash": rb'["a\\"]',
    "backslash outside text": rb"\[1\]",
    "bytes above ASCII": '["é", 😀]'.encode() + b"\xff\0",
    "32 levels": OPENED + CLOSED,
    "32 levels twice": OPENED + CLOSED + b"[" * 32 + b"]" * 32,
    "33 levels": OPENED + b"{}" + CLOSED,
    "33 levels after a closer": b"(" * 32 + b")((",
    "wrong kind": b"[1, 2)",
    "wrong kind further out": b"{[(a)]]",
    "wrong kind at level 32": OPENED + b"}",
    "closer too many": b"(())) (",
    "closer first wins over open text": b'a] "b',
    "one open": b"[1, [2]",
    "many open": b'([{"}])"',
    "open text": b'{"a": "b}',
    "ends after a backslash": b'["a\\',
    "ends after an escaped quote": rb'[] "\"',
    "open text wins over open brackets": b'[["a',
}


def model(data):
    # Swap quoted text for spaces. Only a quote without a partner remains.
    text = re.sub(rb'"([^"\\]|\\.)*"', lambda found: b" " * len(found[0]), data, flags=re.DOTALL)
    opened, deepest = [], 0
    for at, c in enumerate(text):
        if c == ord('"'):
            return f"open text at {at}\n", 1
        if c in PAIRS.values():
            if len(opened) == 32:
                return f"too deep at {at}\n", 1
            opened.append(c)
            deepest = max(deepest, len(opened))
        elif c in PAIRS and (not opened or opened.pop() != PAIRS[c]):
            return f"mismatch at {at}\n", 1
    return (f"{len(opened)} left open\n", 1) if opened else (f"{deepest}\n", 0)


def random_case(rng):
    data = b""
    for _ in range(rng.randrange(5)):
        opened = rng.choices(b"([{", k=rng.choice([1, 2, 3, 5, 31, 32]))
        closed = [c + (1 if c == ord("(") else 2) for c in reversed(opened)]
        data += bytes(opened) + rng.choice([b"", b"a", rb'"]"', rb'"\"("', rb'"\\"', b"()", b"\xe9"]) + bytes(closed)
    data += rng.choice([b"", b"", b"", b"", b"[(", b'"}', b'"\\', b'"\\"'])
    if data and rng.random() < 0.6:
        i = rng.randrange(len(data))
        data = data[:i] + rng.choice([b"", b")", b"]", b"}", b"[", b'"', b"\\"]) + data[i + rng.randrange(2):]
    return data


WORDS = """amount blue "quoted" (draft) order [1] {name} C:\\temp size, north line\nbreak total; café note:
shipping (see below) item returned customer large window table green don't 12.5% v2 :-) ready""".split(" ")


def value(rng, level):
    kind = rng.random()
    if level < 7 and kind < 0.22:
        return {rng.choice("id name tags items owner price notes size".split()): value(rng, level + 1)
                for _ in range(rng.randrange(1, 6))}
    if level < 7 and kind < 0.35:
        return [value(rng, level + 1) for _ in range(rng.randrange(5))]
    if kind < 0.75:
        return " ".join(rng.choices(WORDS, k=rng.randrange(1, 7)))
    return rng.choice([rng.randrange(10**6), rng.randrange(1000) / 4, True, None])


def workload(rng):
    rows = [json.dumps({"id": i, "data": [value(rng, 2) for _ in range(5)]}, ensure_ascii=False) for i in range(2500)]
    return ("[\n" + ",\n".join(rows) + "\n]\n").encode()


def failing_workload(rng):
    return workload(rng).removesuffix(b"]\n") + b"}\n"
