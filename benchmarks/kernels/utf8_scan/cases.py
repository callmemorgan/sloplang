"""Validate UTF-8, count its Unicode scalar values and find the first broken sequence."""

NAMES = "Bad Invalid Truncated Rest need lo hi lead count src rest start total i c at".split()

CASES = {
    "nothing": b"",
    "ASCII": b"plain text\n",
    "one of each length": "aé€😀".encode(),
    "first and last of each range": "\0\x7f\x80\u07ff\u0800\ud7ff\ue000\uffff\U00010000\U0010ffff".encode(),
    "stray continuation byte": b"a\x80",
    "continuation byte too many": b"\xc3\xa9\xa9",
    "overlong in two bytes": b"ab\xc0\x80",
    "largest overlong in two bytes": b"\xc1\xbf",
    "largest overlong in three bytes": b"\xe0\x9f\xbf",
    "largest overlong in four bytes": b"\xf0\x8f\xbf\xbf",
    "first surrogate": b"abc\xed\xa0\x80",
    "above U+10FFFF": b"\xf4\x90\x80\x80",
    "lead F5": b"\xf5\x80\x80\x80",
    "byte FF": b"\xff",
    "byte 7F after a lead": b"\xe2\x7f\x80",
    "byte C0 after a lead": b"\xc3\xc0",
    "byte 7F inside a sequence": b"a\xe2\x82\x7f",
    "byte C0 inside a sequence": b"\xf0\x9f\x98\xc0\x80",
    "cut after one byte": b"a\xc3",
    "cut after two bytes": b"ab\xe2\x82",
    "cut after three bytes": b"\xf0\x9f\x98",
    "invalid wins over truncated": b"\x80\xe2\x82",
    "overlong and cut": b"\xe0\x80",
    "surrogate and cut": b"\xed\xbf",
    "above U+10FFFF and cut": b"\xf4\x90",
}


def valid(data):
    try:
        data.decode()
    except UnicodeDecodeError:
        return False
    return True


def model(data):
    try:
        return f"{len(data.decode())}\n", 0
    except UnicodeDecodeError as error:
        at = error.start
    # The input was cut short if one to three more bytes could complete it.
    truncated = any(valid(data[at:] + more[:n]) for more in (b"\x80\x80\x80", b"\xa0\x80\x80") for n in (1, 2, 3))
    return f"{'truncated' if truncated else 'invalid'} at {at}\n", 1


CHARS = [c.encode() for c in "\0a\x7f\x80é\u07ff\u0800€\ud7ff\ue000\uffff\U00010000😀\U0010ffff"]
# The bytes on both sides of every limit.
LEADS = b"\x80\xbf\xc0\xc1\xc2\xdf\xe0\xe1\xec\xed\xee\xef\xf0\xf1\xf3\xf4\xf5\xff"
LATER = b"\x7f\x80\x8f\x90\x9f\xa0\xbf\xc0"


def random_case(rng):
    parts = rng.choices(CHARS, k=rng.randrange(8))
    if rng.random() < 0.5:
        odd = bytes([rng.choice(LEADS), *rng.choices(LATER, k=rng.randrange(4))])
        parts.insert(rng.randrange(len(parts) + 1), odd)
    data = b"".join(parts)
    return data[:rng.randrange(len(data) + 1)] if rng.random() < 0.2 else data


WORDS = {
    "the of and to in is that for it was with as on be this from which have not are page text, line; (note) 2026 3.14": 80,
    "café naïve über größer señor déjà niño façade Привет мир это слово книга Ελλάδα λόγος": 11,
    "日本語 文字 中文 編集 한국어 문서 हिन्दी शब्द ไทย € – “quoted” it’s … →": 7,
    "😀 🎉 👍 🚀 𝒳 𠮷": 2,
}


def workload(rng):
    lists = [words.split() for words in WORDS]
    chosen = rng.choices(lists, list(WORDS.values()), k=90000)
    return "".join(rng.choice(words) + rng.choice("       \n") for words in chosen).encode()


def failing_workload(rng):
    return workload(rng) + b"caf\xc3 au lait\n"
