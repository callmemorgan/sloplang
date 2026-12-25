"""Two planted bugs in utf8_scan: some overlong three-byte forms and some values above U+10FFFF pass as valid."""

KERNEL = "utf8_scan"

TASK = """
A user has a file that passes this program, although other tools reject it as invalid UTF-8. The user can't share the file, and there may be more than one mistake in the program. Fix it so that it accepts exactly the valid UTF-8 of the Unicode standard. For valid input it still prints the number of Unicode scalar values. The errors keep their form. They are about the first sequence that isn't valid, and N is the position of its first byte, counted from 0. Print "truncated at N" if the input ends inside this sequence and more bytes could still make it valid. Print "invalid at N" in every other case. That includes a sequence at the end of the input that no further bytes could make valid.
"""

PLANTED = {
    "slop": r'''
<<<<<<<
  let lo:u8=if c==224 then 160 else if c==240 then 144 else 128
  let hi:u8=if c==237 then 159 else if c==244 then 143 else 191
=======
  let lo:u8=if c==224 || c==240 then 144 else 128
  let hi:u8=if c==237 || c==244 then 159 else 191
>>>>>>>
''',
    "rs": r'''
<<<<<<<
        224 => 160,
        240 => 144,
=======
        224 | 240 => 144,
>>>>>>>
<<<<<<<
        237 => 159,
        244 => 143,
=======
        237 | 244 => 159,
>>>>>>>
''',
    "cpp": r'''
<<<<<<<
    std::uint8_t lo = c == 224 ? 160 : c == 240 ? 144 : 128;
    std::uint8_t hi = c == 237 ? 159 : c == 244 ? 143 : 191;
=======
    std::uint8_t lo = c == 224 || c == 240 ? 144 : 128;
    std::uint8_t hi = c == 237 || c == 244 ? 159 : 191;
>>>>>>>
''',
    "go": r'''
<<<<<<<
	case 224:
		rest.lo = 160
	case 240:
		rest.lo = 144
	case 237:
		rest.hi = 159
	case 244:
		rest.hi = 143
=======
	case 224, 240:
		rest.lo = 144
	case 237, 244:
		rest.hi = 159
>>>>>>>
''',
}

SOLUTION = {
    "slop": r'''
<<<<<<<
  let lo:u8=if c==224 || c==240 then 144 else 128
  let hi:u8=if c==237 || c==244 then 159 else 191
=======
  let lo:u8=if c==224 then 160 else if c==240 then 144 else 128
  let hi:u8=if c==237 then 159 else if c==244 then 143 else 191
>>>>>>>
''',
    "rs": r'''
<<<<<<<
        224 | 240 => 144,
=======
        224 => 160,
        240 => 144,
>>>>>>>
<<<<<<<
        237 | 244 => 159,
=======
        237 => 159,
        244 => 143,
>>>>>>>
''',
    "cpp": r'''
<<<<<<<
    std::uint8_t lo = c == 224 || c == 240 ? 144 : 128;
    std::uint8_t hi = c == 237 || c == 244 ? 159 : 191;
=======
    std::uint8_t lo = c == 224 ? 160 : c == 240 ? 144 : 128;
    std::uint8_t hi = c == 237 ? 159 : c == 244 ? 143 : 191;
>>>>>>>
''',
    "go": r'''
<<<<<<<
	case 224, 240:
		rest.lo = 144
	case 237, 244:
		rest.hi = 159
=======
	case 224:
		rest.lo = 160
	case 240:
		rest.lo = 144
	case 237:
		rest.hi = 159
	case 244:
		rest.hi = 143
>>>>>>>
''',
}

CASES = {
    "text": "naïve café, 5 € 😀\n".encode(),
    "overlong three-byte form": b"tea \xe0\x9a\x80 cup\n",
    "above U+10FFFF": b"tea \xf4\x95\x80\x80 cup\n",
    "first and last overlong form that passed": b"\xe0\x90\x80\xe0\x9f\xbf",
    "last overlong form in three bytes": b"a\xe0\x9f\xbf",
    "smallest value in three bytes": b"\xe0\xa0\x80",
    "first value above U+10FFFF": b"\xf4\x90\x80\x80",
    "last value that passed": b"abc\xf4\x9f\xbf\xbf",
    "largest value": b"\xf4\x8f\xbf\xbf",
    "overlong form in four bytes": b"\xf0\x8f\xbf\xbf",
    "smallest value in four bytes": b"\xf0\x90\x80\x80",
    "both sides of the surrogates": b"\xed\x9f\xbf\xee\x80\x80",
    "last surrogate": b"\xed\xbf\xbf",
    "lead bytes without a special limit": b"\xe1\x80\x80\xec\xbf\xbf\xee\x80\x80\xf1\x80\x80\x80\xf3\xbf\xbf\xbf",
    "byte order mark and noncharacters": "\ufeffa\ufdd0\uffff\U0010fffe".encode(),
    "overlong form cut off": b"ab\xe0\x9f",
    "value above U+10FFFF cut off": b"ab\xf4\x90\x80",
    "smallest value in three bytes cut off": b"ab\xe0\xa0",
    "largest value cut off": b"ab\xf4\x8f\xbf",
    "lead byte alone": b"\xc3\xa9\xf4",
    "the first bad sequence wins": b"\xe2\x82\xac\xf4\x90\x80\x80\xe0\x90\x80\xc3",
    "bad byte later in an overlong form": b"a\xe0\x90b",
}


# Table 3-7 of the Unicode standard: which bytes each kind of valid sequence consists of.
TABLE = """
00..7F
C2..DF 80..BF
E0 A0..BF 80..BF
E1..EC 80..BF 80..BF
ED 80..9F 80..BF
EE..EF 80..BF 80..BF
F0 90..BF 80..BF 80..BF
F1..F3 80..BF 80..BF 80..BF
F4 80..8F 80..BF 80..BF
"""
ROWS = [[[int(end, 16) for end in field.split("..")] for field in row.split()] for row in TABLE.split("\n") if row]


def model(data):
    at = total = 0
    while at < len(data):
        # The input may end early, so compare as many bytes as there are.
        row = next((row for row in ROWS if all(x[0] <= byte <= x[-1] for x, byte in zip(row, data[at:]))), None)
        if not row:
            return f"invalid at {at}\n", 1
        if len(data) < at + len(row):
            return f"truncated at {at}\n", 1
        at += len(row)
        total += 1
    return f"{total}\n", 0


def random_case(rng):
    good = [c.encode() for c in "a \nz\x7f\x80é\u07ff\u0800€\u0fff\ud7ff\ue000\uffff\U00010000😀\U0010ffff"]
    data = b"".join(rng.choices(good, k=rng.randrange(6)))
    kind = rng.random()
    if kind < 0.35:
        return data
    # Put the second byte near a limit of its lead byte. The rest is usually fine.
    lead = rng.choice((0xe0, 0xe0, 0xe0, 0xf4, 0xf4, 0xf4, 0xed, 0xf0, 0xe1, 0xc2, 0xc1, 0xf5))
    size = 2 if lead < 0xe0 else 3 if lead < 0xf0 else 4
    second = rng.choice((0x7f, 0x80, 0x8f, 0x90, 0x90, 0x98, 0x9f, 0x9f, 0xa0, 0xbf, 0xc0))
    sequence = bytes([lead, second, *rng.choices((0x80, 0x9f, 0xa0, 0xbf, 0x41), (4, 4, 4, 4, 1), k=2)])[:size]
    if kind < 0.65:
        return data + sequence[:rng.randrange(1, size)]
    return data + sequence + b"".join(rng.choices(good, k=rng.randrange(3)))
