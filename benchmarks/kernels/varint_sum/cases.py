"""Decode unsigned LEB128 numbers and add them, wrapping at 64 bits."""

NAMES = "Bad Truncated TooLong decode sum src at start value shift b total".split()
TOP = 2**64 - 1


def encode(*values, pad=0):
    """Write each value with its low seven bits first. Padding adds empty high groups."""
    data = bytearray()
    for value in values:
        groups = [value >> i & 127 for i in range(0, max(value.bit_length(), 1), 7)] + [0] * pad
        data += bytes(c | 128 for c in groups[:-1]) + bytes(groups[-1:])
    return bytes(data)


FULL = b"\xff" * 9

CASES = {
    "nothing": b"",
    "zero": b"\x00",
    "one byte": b"\x7f",
    "two bytes": b"\x80\x01",
    "several": encode(1, 300, 0, 16383, 16384, 2**32),
    "every length": encode(*(2**i for i in range(0, 64, 7))),
    "largest": FULL + b"\x01",
    "largest in nine bytes": encode(2**63 - 1),
    "smallest in ten bytes": encode(2**63),
    "wraps to zero": encode(TOP, 1),
    "wraps twice": encode(TOP, TOP, 5),
    "padded zero": b"\x80\x00\x05",
    "padded to ten bytes": encode(5, pad=9) + encode(7),
    "truncated first": b"\x80",
    "truncated last": encode(1, 300) + b"\xac",
    "truncated after nine bytes": b"\x01" + FULL,
    "truncated after wrapping": encode(TOP, TOP) + b"\xff\xff",
    "tenth byte too large": encode(3) + FULL + b"\x02",
    "tenth byte has a high bit": FULL + b"\x7f",
    "eleven bytes": encode(300) + b"\x80" * 10 + b"\x00",
    "eleven bytes with a one": FULL + b"\x81\x00",
    "too long wins over truncated": b"\x05" + b"\x80" * 10,
    "first error wins": encode(1) + FULL + b"\x02\x80",
}


def model(data):
    total = at = 0
    while at < len(data):
        end = at
        while end < len(data) and data[end] >= 128:
            end += 1
        number = data[at:end + 1]
        # Nine bytes hold 63 bits. A tenth can only add the last one.
        if len(number) >= 10 and number[9] > 1:
            return f"too long at {at}\n", 1
        if end == len(data):
            return f"truncated at {at}\n", 1
        total += sum(c % 128 * 128**i for i, c in enumerate(number))
        at = end + 1
    return f"{total % 2**64}\n", 0


def random_case(rng):
    data = b"".join(encode(rng.getrandbits(rng.randrange(1, 65)), pad=rng.choice([0, 0, 0, 1])) for _ in range(rng.randrange(6)))
    if data and rng.random() < 0.3:
        i = rng.randrange(len(data))
        data = data[:i] + rng.choice([b"", b"\x80", b"\xff\xff", b"\x01", b"\x02"]) + data[i + 1:]
    ending = rng.random()
    if ending < 0.2:
        data += bytes(rng.randrange(128, 256) for _ in range(rng.randrange(8, 11))) + bytes([rng.randrange(4)])
    elif ending < 0.4:
        data = data[:-1]
    return data


def workload(rng):
    # Most numbers in real files are short, but every length occurs.
    lengths = rng.choices(range(1, 11), [50, 25, 10, 5, 3, 2, 1, 1, 1, 2], k=150000)
    return encode(*(rng.randrange(128**(n - 1), min(128**n, TOP + 1)) for n in lengths))


def failing_workload(rng):
    return workload(rng) + b"\xff\xff"
