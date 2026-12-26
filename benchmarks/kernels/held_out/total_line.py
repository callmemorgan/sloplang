"""A total below the column of money_format."""

from ..money_format.cases import HIGH, LOW, text

KERNEL = "money_format"

TASK = """
People add up these columns by hand, so print the total as well. After the last amount comes a line of 16 dashes (`-`). Below it comes a line with the sum of all amounts, in the same format as the amounts and right-aligned to the same 16 characters. For the amounts `250` and `-1000`, that last line is `           -7.50`. A single amount gets the dashes and a total too. If there are no amounts, the program prints nothing at all, as today.

A total that needs more than 16 characters doesn't fit. The program then prints only the line `total too wide`, without the amounts or the dashes, and ends with exit status 1.

An amount that doesn't fit is still reported exactly as today, with `too wide at row ` and the first such row. This error wins over the one for the total, no matter how large the sum of all amounts would be.
"""

SOLUTION = {
    "slop": r'''
<<<<<<<
type TooWide = {row:usize}
=======
type Problem = TooWide(usize) | TotalTooWide
>>>>>>>
<<<<<<<
// Write one right-aligned line per amount, padded with spaces to the width.
fn format(in amounts:[i64],mut buffer:Vec[u8],width:usize)->Result[Unit,TooWide] = {
  buffer.clear()
  for row in 0..amounts.len {
    let cents=amounts[row]
    let size=measure(cents)
    if size>width { return Err(TooWide(row)) }
    for i in size..width { buffer.push(32) }
    put(mut buffer,cents)
    buffer.push(10)
  }
  Ok()
}
=======
// Append one right-aligned line, padded with spaces to the width. Return false if the amount does not fit.
fn put_line(mut buffer:Vec[u8],cents:i64,width:usize)->Bool = {
  let size=measure(cents)
  if size>width { return false }
  for i in size..width { buffer.push(32) }
  put(mut buffer,cents)
  buffer.push(10)
  true
}

// Write one line per amount, a line of dashes and the total. Without amounts, write nothing.
fn format(in amounts:[i64],mut buffer:Vec[u8],width:usize)->Result[Unit,Problem] = {
  buffer.clear()
  if amounts.len==0 { return Ok() }
  let mut total:i64=0
  for row in 0..amounts.len {
    let cents=amounts[row]
    if !put_line(mut buffer,cents,width) { return Err(TooWide(row)) }
    total=total+cents
  }
  for i in 0..width { buffer.push(45) }
  buffer.push(10)
  if !put_line(mut buffer,total,width) { return Err(TotalTooWide) }
  Ok()
}
>>>>>>>
<<<<<<<
    Err(wide) => {
      print_bytes("too wide at row ")
      print_num(wide.row)
      1
    }
=======
    Err(problem) => {
      match problem {
        TooWide(row) => {
          print_bytes("too wide at row ")
          print_num(row)
        },
        TotalTooWide => print_line("total too wide")
      }
      1
    }
>>>>>>>
''',
}

# The largest and the smallest amount that fit into 16 characters.
MOST, LEAST = 999999999999, -99999999999

CASES = {
    "the example": text(250, -1000),
    "several amounts": text(1999, 5, 123456, 70000),
    "nothing": b"",
    "only spaces": b" \n\n",
    "one amount": text(4200),
    "one negative amount": text(-5),
    "one zero": text(0),
    "amounts that cancel out": text(12345, -12000, -345),
    "a total just below zero": text(100, -101),
    "the total gets a comma": text(99999, 1),
    "the total loses its commas": text(100000000, -99999999),
    "the largest total": text(MOST - 1, 1),
    "one cent more": text(MOST, 1),
    "the smallest total": text(LEAST + 1, -1),
    "one cent less": text(LEAST, -1),
    "the total is too wide only on the way": text(MOST, MOST, 5, LEAST, *[LEAST] * 10),
    "a total far too wide": text(*[MOST] * 12),
    "a wide amount": text(1, MOST + 1),
    "a wide amount after the total is too wide": text(MOST, MOST, LEAST - 1, 7),
    "a wide amount that would cancel out": text(5, MOST + 1, LEAST - 1),
    "amounts with a huge sum": text(3, HIGH, HIGH),
    "amounts with a huge negative sum": text(-3, 4, LOW, LOW),
}


def model(data):
    amounts = [int(field) for field in data.split()]
    if not amounts:
        return "", 0
    lines = [f"{'-' if cents < 0 else ''}{abs(cents) // 100:,}.{abs(cents) % 100:02}" for cents in (*amounts, sum(amounts))]
    for row, line in enumerate(lines):
        if len(line) > 16:
            return ("total too wide\n" if row == len(amounts) else f"too wide at row {row}\n"), 1
    lines.insert(len(amounts), "-" * 16)
    return "".join(f"{line:>16}\n" for line in lines), 0


def random_case(rng):
    # Small amounts, amounts close to the widest ones, and in some inputs a few that are too wide.
    kind = rng.choice(["small", "small", "large", "large", "large", "wide"])
    amounts = []
    for _ in range(rng.randrange(8)):
        cents = rng.choice([1, 1, -1]) * rng.randrange(10**rng.randrange(1, 10))
        if kind != "small" and rng.random() < 0.6:
            cents = rng.choice([MOST, MOST, LEAST, MOST // 2, LEAST // 2]) + rng.randint(-3, 0) * (1 if cents > 0 else -1)
        if kind == "wide" and rng.random() < 0.4:
            cents = rng.choice([MOST + 1, LEAST - 1, HIGH, LOW])
        amounts.append(cents)
    return text(*amounts)
