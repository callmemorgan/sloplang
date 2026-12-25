"""Count the occurrences of a short needle that do not overlap, and report the first and last."""

import re

NAMES = "Hits count first last EmptyNeedle Missing matches search text needle at i".split()

# The first line is the needle. The rest is the text.
CASES = {
    "one": b"cat\na cat sat\n",
    "several": b"an\nbanana and an ant\n",
    "single byte": b"a\nabracadabra",
    "whole text": b"needle\nneedle",
    "at both ends": b"ab\nab cd ab",
    "side by side": b"ab\nababab",
    "no overlaps": b"aa\naaaaa",
    "overlap hides the last": b"aba\nababa",
    "restart inside a near miss": b"aab\naaab",
    "text of several lines": b"b\na\nb\n\nb\n",
    "carriage return": b"a\r\na\na\r\n",
    "zero bytes": b"\0\0\n\0a\0\0",
    "bytes above ASCII": b"\xc3\xa9\nC\xa9\xc3)\xc3\xa9\xe9",
    "absent": b"dog\na cat sat\n",
    "wrong last byte": b"cat\ncar cab ca",
    "cut off by the end": b"needle\na needl",
    "needle longer than the text": b"needle\nneed",
    "case matters": b"Cat\ncat\n",
    "empty text": b"a\n",
    "no text line": b"a",
    "empty needle": b"\nabc",
    "empty needle and text": b"\n",
    "nothing": b"",
}


def model(data):
    needle, _, text = data.partition(b"\n")
    if not needle:
        return "empty needle\n", 1
    # The regular expression engine also continues after the end of each match.
    found = [match.start() for match in re.finditer(re.escape(needle), text)]
    if not found:
        return "missing\n", 1
    return f"{len(found)} {found[0]} {found[-1]}\n", 0


def random_case(rng):
    letters = rng.choice([b"a", b"ab", b"ab\n", b"aA\xe1"])
    text = bytes(rng.choices(letters, k=rng.randrange(30)))
    if text and rng.random() < 0.5:
        lo = rng.randrange(len(text))
        needle = text[lo:lo + rng.randrange(1, 6)]
    else:
        needle = bytes(rng.choices(letters, k=rng.randrange(5)))
    return needle.replace(b"\n", b"") + b"\n" + text


COMMON = """the the the the of of and and to to in a a that that is was it for on are with as they at be this from
have or by one had not but what all were when we there can an your which their said if do will each about how up
out them then she many some so these would other into has more her two like him see time could no make than first
been its who now people my made over did down only way find use may water long little very after words called
just where most know through back much before go good new write our me man too any day same right look think
also around another came come work three must because does part even place well such here take why things help
put years different away again off went old number great tell men say small every found still between name should
home big give air line set own under read last never us left end along while might next sound below saw something
thought both few those always looked show large often together asked house world going want school important""".split()
RARE = "theory therefore themselves theater temperature statement history interest".split()


def prose(rng):
    lines = []
    for _ in range(9000):
        words = rng.choices(COMMON, k=rng.randrange(8, 16))
        if rng.random() < 0.3:
            words[rng.randrange(len(words))] = rng.choice(RARE)
        lines.append(" ".join(words).capitalize() + rng.choice(".....,,?!") + "\n")
    return "".join(lines).encode()


def workload(rng):
    return b"theory\n" + prose(rng)


def failing_workload(rng):
    return b"theorem\n" + prose(rng)
