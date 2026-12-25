"""Sum one column of a CSV file in a single pass and stop at the first bad row.

The first line of the input is the zero-based column number. The rest is CSV.

- A comma ends a field and a newline ends a row. The last newline is optional.
  An empty line is a row with one empty field. No bytes at all means no rows.
- A quote at the start of a field opens a quoted field. Commas and newlines are
  data until the closing quote, and two quotes stand for one quote.
- A quote anywhere else in an unquoted field is an ordinary data byte. After a
  closing quote, everything up to the next comma or newline is data too.
- The selected field must hold one or more decimal digits and nothing else. It
  can have quotes around it. Leading zeros are fine.

The error is the first one met while scanning from left to right, and it names
the zero-based row. A newline inside quotes does not start a new row.

- "bad number" at the first byte that cannot belong to the number, or at the end
  of a field without digits.
- "too big" at the digit that takes the number past 2**64-1, or at the end of the
  field that takes the total past it.
- "missing column" at the end of a row without the selected field.
- "open quote" at the end of an input that stops inside quotes.
"""

import re

NAMES = """Bad MissingColumn BadNumber TooBig OpenQuote State Start Plain Quoted Closed extend add total src column sum n
digit empty state field row c""".split()
TOP = 2**64 - 1

CASES = {
    "first column": b"0\n1,x\n20,y\n",
    "last column": b"2\na,b,7\nc,d,8\n",
    "commas and newlines in quotes": b'1\n"a,\nb","12"\n"\n",2\nc,30\n',
    "doubled quotes": b'1\n"say ""hi"", then go",5\n"""",6\n',
    "quotes that are data": b'1\na"b,5\nc",6\n"a"b"c,7\n"a" "b,8\n',
    "extra columns and an empty last field": b"0\n1,,\n2\n",
    "no rows": b"5\n",
    "only a column number": b"0",
    "largest": b"0\n018446744073709551614\n1\n",
    "largest total without a final newline": b"0\n18446744073709551614\n1",
    "one past the largest before a bad byte": b"0\n1\n18446744073709551616x\n",
    "total past the largest": b"0\n18446744073709551615\n0\n1,x\n",
    "total past the largest without a final newline": b"0\n18446744073709551615\n1",
    "too big before a bad byte": b"0\n99999999999999999999x\n",
    "bad byte before too big": b"0\n18446744073709551615\n1:9999999999999999999\n",
    "empty field at the end": b"1\na,1\nb,",
    "empty quotes at the end": b'0\n1\n""',
    "number after a closing quote": b'0\n"1"2\n',
    "doubled quote in a number": b'0\n"1""2"\n',
    "missing column at the end": b"2\na,b,1\na,b",
    "empty line": b"1\na,1\n\nb,2\n",
    "empty line in the first column": b"0\n1\n\n2\n",
    "row numbers skip quoted newlines": b'1\n"\n\n",1\nb,/2\n',
    "open quote before the column": b'2\nx,y,1\nz,"y,2\nx,y,3\n',
    "bad byte before an open quote": b'0\n1\n"2\n',
}
# The body and the closing quote of a quoted field, then the data after it.
QUOTED = re.compile(rb'"((?:[^"]|"")*)("?)([^,\n]*)')
PLAIN = re.compile(rb"([^,\n]*)()()")


def model(data):
    first, _, src = data.partition(b"\n")
    column = int(first)
    at = row = total = 0
    while at < len(src):
        field = 0
        while True:
            quoted = src.startswith(b'"', at)
            found = (QUOTED if quoted else PLAIN).match(src, at)
            body, closing, rest = found.groups()
            if field == column:
                digits = re.match(rb"[0-9]*", body)[0]
                n = int(digits or b"0")
                if n > TOP:
                    return f"too big at row {row}\n", 1
                if digits != body:
                    return f"bad number at row {row}\n", 1
            if quoted and not closing:
                return f"open quote at row {row}\n", 1
            if field == column:
                if rest or not digits:
                    return f"bad number at row {row}\n", 1
                total += n
                if total > TOP:
                    return f"too big at row {row}\n", 1
            at = found.end()
            if not src.startswith(b",", at):
                break
            field, at = field + 1, at + 1
        if field < column:
            return f"missing column at row {row}\n", 1
        row, at = row + 1, at + 1
    return f"{total}\n", 0


def random_case(rng):
    column = rng.randrange(3)
    if rng.random() < 0.3:
        src = b"".join(rng.choices([b"0", b"7", b",", b",", b"\n", b'"', b'"', b"x"], k=rng.randrange(12)))
        return b"%d\n" % column + src
    rows, left = [], TOP
    for _ in range(rng.randrange(6)):
        fields = [rng.choice([b"", b"a", b"b c", b'"d,e"', b'"f\ng"', b'"h""i"', b'j"k']) for _ in range(rng.randrange(3, 5))]
        # Aim at both limits: the largest total, the largest number and one more.
        n = rng.choices([rng.randrange(100), rng.randrange(TOP // 4), left, left + 1, TOP + rng.randrange(2, 6)], [6, 3, 2, 1, 1])[0]
        left = max(left - n, 0)
        fields[column] = rng.choice([b"%d", b"%d", b'"%d"', b"0%d"]) % n
        rows.append(b",".join(fields))
    src = b"\n".join(rows) + rng.choice([b"", b"\n"])
    if src and rng.random() < 0.4:
        i = rng.randrange(len(src))
        src = src[:i] + rng.choice([b"", b",", b"\n", b'"', b'""', b"9", b"/", b":"]) + src[i + 1:]
    return b"%d\n" % column + src


FIRST = "Ada Ben Chloe Daniel Elena Farid Grace Hugo Ines Jonas Keiko Liam Maria Noah Olga Priya".split()
LAST = "Adams Baker Costa Dubois Evans Fischer Garcia Hansen Ivanov Jones Kim Lopez Moreau Novak".split()
ITEM = "desk lamp,office chair,notebook,standing desk,monitor arm,keyboard,cable box,whiteboard".split(",")
NOTE = ["", "", "", "gift", "second order", '"fragile, handle with care"', '"called ""urgent"" by phone"', '"left at desk, floor 3"']


def orders(rng):
    """Yield rows with an order number, a date, a customer, an item, a price in cents, a quantity and a note."""
    for order in range(100000, 109000):
        cents = str(rng.randrange(100, 10**rng.randrange(3, 8)))
        yield ",".join([
            str(order), f"2026-{rng.randrange(1, 13):02}-{rng.randrange(1, 29):02}",
            f'"{rng.choice(LAST)}, {rng.choice(FIRST)}"', rng.choice(ITEM),
            f'"{cents}"' if rng.random() < 0.2 else cents, str(rng.randrange(1, 20)), rng.choice(NOTE),
        ]) + "\n"


def workload(rng):
    return ("4\n" + "".join(orders(rng))).encode()


def failing_workload(rng):
    return workload(rng) + b'109000,2026-12-31,"Kim, Ada",notebook,n/a,1,\n'
