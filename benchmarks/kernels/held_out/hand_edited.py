"""decimal_parse accepts files that people edit by hand: spaces, comments and lines without a number."""

from ..decimal_parse.cases import HIGH, LOW

KERNEL = "decimal_parse"

TASK = """
People now write these files by hand, so please make the program less strict. A `#` makes the rest of the line a comment. Spaces, tabs and carriage returns don't matter at the start of a line, at its end or before a comment. Lines with nothing else on them are skipped, and a file without numbers prints `0`.

Nothing may stand between the characters of a number. The first bad line still ends the program with exit status 1 and one of these messages. Positions still count the file's bytes from zero:

- `empty number at` gives the position of a minus sign with nothing after it that matters.
- `bad digit at` gives the position of the first byte that can't be part of the number. For `1 2` and `- 2`, that's the space.
- `too big at`, for a number or the total, gives the position where the number starts, including its minus sign. For a too big number with bad bytes, either message is fine.
"""

SOLUTION = {
    "slop": r'''
<<<<<<<
// Parse src[lo..hi] as a signed decimal. Errors carry a byte offset.
=======
// Check for a byte that may stand around a number.
fn is_space(c:u8)->Bool !{} = c==32 || c==9 || c==13

// Parse src[lo..hi] as a signed decimal. Errors carry a byte offset.
>>>>>>>
<<<<<<<
// Add one number per line. The last newline is optional.
=======
// Add the numbers, at most one per line. Skip comments and the space around numbers. The last newline is optional.
>>>>>>>
<<<<<<<
    let mut hi=lo
    while hi<src.len && src[hi]!=10 decreases src.len-hi { hi=hi+1 }
    match total +? number(src,lo,hi)? {
      Ok(next) => { total=next },
      Err(e) => { return Err(TooBig(lo)) }
    }
    lo=hi+1
=======
    let mut end=lo
    while end<src.len && src[end]!=10 decreases src.len-end { end=end+1 }
    let mut start=lo
    while start<end && is_space(src[start]) decreases end-start { start=start+1 }
    let mut hi=start
    while hi<end && src[hi]!=35 decreases end-hi { hi=hi+1 }
    while hi>start && is_space(src[hi-1]) decreases hi { hi=hi-1 }
    if start<hi {
      match total +? number(src,start,hi)? {
        Ok(next) => { total=next },
        Err(e) => { return Err(TooBig(start)) }
      }
    }
    lo=end+1
>>>>>>>
''',
}

CASES = {
    "a list with comments": b"# rent and food\n-800 # rent\n-120\n\n2500 # pay\n",
    "spaces and tabs around numbers": b"  12\n\t-5 \t\n7  \n",
    "carriage returns": b"12\r\n\r\n-5\r\n",
    "no final newline after a comment": b"3\n4 # four",
    "comment right after the number": b"3#4\n5#\n",
    "comment with a second sign": b"1 # 2 # 3\n4\n",
    "only comments and spaces": b"# nothing\n   \n\t# here\n",
    "one empty line": b"\n",
    "spaces without a newline": b"  ",
    "minus alone after spaces": b"5\n  -  \n",
    "minus before a comment": b"\n -# 5\n",
    "space after the minus": b"1\n - 2\n",
    "space between digits": b"# x\n  1 2 # y\n",
    "carriage return between digits": b"1\r2\r\n",
    "letter after spaces": b"  x1\n",
    "form feed after the number": b"1\n2\x0c\n",
    "plus after a tab": b"\t+1\n",
    "two minus signs": b" --1\n",
    "largest with spaces": b"  9223372036854775807 # most\n",
    "smallest with spaces": b"  -9223372036854775808\t\r\n",
    "one above the largest": b"1\n  9223372036854775808 # too much\n",
    "one below the smallest": b"\n\t -9223372036854775809\n",
    "sum too large": b"9223372036854775807 # most\n\n   1\n",
    "sum too small": b"-9223372036854775808\n# one more\n -1\n",
    "the first bad line counts": b"1\n 2x\n -\n",
}


def model(data):
    total = offset = 0
    for line in data.split(b"\n"):
        before_comment = line.split(b"#")[0]
        number = before_comment.strip(b" \t\r")
        at = offset + before_comment.find(number)
        offset += len(line) + 1
        if not number:
            continue
        if number == b"-":
            return f"empty number at {at}\n", 1
        for i, c in enumerate(number):
            if c not in b"0123456789" and not (i == 0 and c == ord("-")):
                return f"bad digit at {at + i}\n", 1
        total += int(number)
        if not LOW <= int(number) <= HIGH or not LOW <= total <= HIGH:
            return f"too big at {at}\n", 1
    return f"{total}\n", 0


def random_case(rng):
    def space():
        return "".join(rng.choices(" \t\r", k=rng.choice([0, 0, 1, 2])))

    def comment():
        return rng.choice(["", "", "", "#", "# 7", "#-", "# a # b"])

    lines = [space() + str(rng.randrange(-99, 100)) + space() + comment() for _ in range(rng.randrange(5))]
    lines += [space() + comment() for _ in range(rng.randrange(3))]
    rng.shuffle(lines)
    # At most two special numbers. None of them is both too big and written with a bad byte.
    for _ in range(rng.choice([0, 1, 1, 2])):
        special = rng.choice([
            "-",
            rng.choice(["1 2", "- 2", "-\t2", "3\r4", "x", "12x", "+1", "--1", "1-", "-x", "5/", ":5", "1.5"]),
            str(rng.choice([HIGH + 1, LOW - 1, 10**19, -10**30])),
            str(rng.choice([HIGH, LOW, HIGH - 50, LOW + 50])),
        ])
        lines.insert(rng.randint(0, len(lines)), space() + special + space() + comment())
    return ("\n".join(lines) + rng.choice(["", "\n"])).encode()
