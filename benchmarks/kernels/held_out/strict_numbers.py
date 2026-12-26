"""varint_sum accepts only the shortest way to write each number, and a total that doesn't fit is an error."""

from ..varint_sum.cases import FULL, TOP, encode

KERNEL = "varint_sum"

TASK = """
Make the program stricter. We compare these files by checksum, so each number must have only one form, and a total that wrapped unnoticed has cost us a day.

A number must use as few bytes as possible. If it has more than one byte and its last byte is 0, print `padded at ` and the position of its first byte. A single byte 0 is still the number zero. Empty input still gives `0`.

The total must no longer wrap. It may reach 18446744073709551615. If a number would take it past that, print `total too large at ` and the position of that number's first byte.

Both work like the existing errors: positions count bytes from 0, only that line is printed, and the exit status is 1. The first bad number ends the run. If both apply to it, it is padded. The rules for `truncated` and `too long` stay the same, so more than ten bytes are too long even if the last one is 0.
"""

SOLUTION = {
    "slop": r'''
<<<<<<<
type Bad = Truncated(usize) | TooLong(usize)

// Read one number, low seven bits first, and move past it.
=======
use std.arithmetic.{Overflow}
use std.result.{map_error}

type Bad = Truncated(usize) | TooLong(usize) | Padded(usize) | TotalTooLarge(usize)

// Read one number, low seven bits first, and move past it. Only its shortest form is valid.
>>>>>>>
<<<<<<<
    value=value | u64(b&127)<<shift
=======
    if shift>0 && b==0 { return Err(Padded(start)) }
    value=value | u64(b&127)<<shift
>>>>>>>
<<<<<<<
// Add every number. The total wraps at 64 bits.
=======
// Add every number. The total has to fit in 64 bits.
>>>>>>>
<<<<<<<
  while at<src.len decreases src.len-at { total=total +% decode(src,mut at)? }
=======
  while at<src.len decreases src.len-at {
    let start=at
    let value=decode(src,mut at)?
    total=map_error(total +? value,|e| TotalTooLarge(start))?
  }
>>>>>>>
<<<<<<<
    TooLong(at) => fail("too long",at)
=======
    TooLong(at) => fail("too long",at),
    Padded(at) => fail("padded",at),
    TotalTooLarge(at) => fail("total too large",at)
>>>>>>>
''',
}

CASES = {
    "several": encode(1, 300, 0, 16383, 16384),
    "padded first": b"\x85\x00",
    "padded later": encode(1, 300) + b"\x85\x00" + encode(7),
    "padded zero": encode(9) + b"\x80\x00",
    "padded by two bytes": encode(2) + b"\xff\x80\x00",
    "padded to ten bytes": encode(300) + encode(5, pad=9),
    "padded to eleven bytes is too long": encode(300) + encode(5, pad=10),
    "an empty group inside a number": encode(3, 2**14, 2**21 + 1),
    "single zeros": b"\0\0\0",
    "a zero after a number": b"\x80\x01\x00",
    "largest total": encode(TOP - 300, 299, 0, 1),
    "zero after the largest total": encode(TOP, 0, 0),
    "one past the largest total": encode(TOP - 300, 299, 1, 0, 1, 5),
    "past the largest total by far": encode(4, TOP, TOP),
    "two halves": encode(2**63, 2**63),
    "padded wins over the total": encode(TOP) + b"\x81\x00",
    "padded before the total": b"\x81\x00" + encode(TOP, TOP),
    "the total comes before a padded number": encode(TOP, 1) + b"\x81\x00",
    "the total comes before a truncated number": encode(TOP, 2) + b"\x81",
    "truncated wins at the end": encode(TOP) + b"\x81",
    "truncated after an empty group": encode(6) + b"\x80",
    "tenth byte too large": encode(TOP) + FULL + b"\x02",
}


def model(data):
    total = at = 0
    while at < len(data):
        size = next((size for size, c in enumerate(data[at:], 1) if c < 128), None)
        number = data[at:at + size] if size else data[at:]
        # Ten bytes hold 70 bits, and only 64 of them may be used.
        if len(number) > 10 or len(number) == 10 and number[9] > 1:
            return f"too long at {at}\n", 1
        if size is None:
            return f"truncated at {at}\n", 1
        if size > 1 and number[-1] == 0:
            return f"padded at {at}\n", 1
        total += sum((c & 127) << 7 * i for i, c in enumerate(number))
        if total > TOP:
            return f"total too large at {at}\n", 1
        at += size
    return f"{total}\n", 0


def random_case(rng):
    values = [rng.getrandbits(rng.randrange(1, 57)) for _ in range(rng.randrange(5))]
    if rng.random() < 0.45:
        # Reach the largest total exactly, or miss it by a little.
        values += [TOP - sum(values) - rng.randrange(4), rng.randrange(4), rng.randrange(3)]
    parts = [encode(value) for value in values]
    if rng.random() < 0.6:
        value = rng.choice([0, 1, 127, 128, rng.getrandbits(40)])
        if rng.random() < 0.3:
            # A truncated number only makes sense at the end.
            parts = parts[:3] + [encode(value + 128)[:-1]]
        else:
            bad = [encode(value, pad=1), encode(value, pad=rng.randrange(1, 5)), encode(value, pad=11), FULL + bytes([rng.randrange(4)])]
            parts.insert(rng.randint(0, len(parts)), rng.choice(bad))
    return b"".join(parts)
