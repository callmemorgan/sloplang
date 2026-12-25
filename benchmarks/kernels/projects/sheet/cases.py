"""A tiny spreadsheet that reads formulas, works them out and prints every cell.

The text

- Each line sets one cell, as in `B2 = (A1 + 3) * -2`. A newline ends a line, and
  the last line doesn't need one. A blank line has nothing but spaces. It is
  skipped but counted.
- A cell is a letter from A to H and a row from 1 to 99 without leading zeros. Any
  capital letter and all digits right after it are one token, so `A100`, `A07` and
  `I1` are cells that don't exist, not two tokens.
- A number is one or more decimal digits, at most 9223372036854775807. Leading
  zeros are fine. A sign isn't part of the number, so `-9223372036854775808` is
  too big.
- The other tokens are + - * / ( ) and =. Spaces can stand before and after any
  token, but not inside a cell or a number. All other bytes are unknown, including
  tabs, carriage returns and small letters.
- A sum has products joined by + and -. A product has factors joined by * and /.
  Both work from left to right. A factor is a value with at most one sign, + or -,
  in front. A value is a number, a cell or a sum in parentheses. So `2--3` and
  `2*-3` are fine, but `2---3` isn't. At most 50 parentheses can be open at once.
- A line has a cell, =, a sum and nothing else. A cell can be set only once.

Mistakes in the text

The whole text is read before any cell is worked out. The first mistake from top
to bottom and from left to right stops the program. It prints only `line N: REASON
at column C` and exits with 1. Lines and columns count from 1, columns in bytes.
The column is the start of the token that is wrong or doesn't fit. The end of a
line is a token too, one column past its last byte, which can be a space. Nothing
after that token matters, not even an unknown byte. The reasons are

- `unknown character`, `no such cell` and `number too big` for a wrong token,
- `cell already set` for the cell at the start of a line,
- `nesting too deep` for a parenthesis that opens inside 50 others,
- `expected WANTED but found TOKEN` for a token that doesn't fit. WANTED is `a
  cell` at the start of a line, `=` after that cell and `a value` where a value has
  to start, also after a sign. After a sum it is `)` if a parenthesis is open and
  `an operator` if not. TOKEN is the number without leading zeros, the cell, the
  character or `the end`.

The values

Numbers are signed 64-bit integers. Division rounds toward zero. A cell that isn't
set counts as 0. Cells can use cells that are set later in the text.

The cells that are set are worked out in the order of the output, by column and
then by row. A formula goes from left to right, and each operator runs as soon as
both of its operands are known. A minus sign in front of a value subtracts it from
0 as soon as it is known. When a formula gets to a cell that has no value yet, that
cell is worked out completely before the formula goes on. No cell is worked out
twice. The first failure stops the program. It prints only `CELL: REASON`, with the
cell whose formula was running, and exits with 1. The reasons are

- `depends on itself` when a formula gets to its own cell or to a cell that waits
  for this formula,
- `division by zero`, even for 0 / 0,
- `number too big` when a result doesn't fit, also in the middle of a formula. The
  smallest number divided by -1 or with a minus sign in front doesn't fit.

Otherwise the program prints `CELL = VALUE` for every cell that is set, one per
line, by column and then by row, and exits with 0. Without cells it prints nothing.
"""

import re
import sys

sys.setrecursionlimit(200000)  # The model follows chains of up to 792 cells, each with nested parentheses.
LARGEST, SMALLEST = 2**63 - 1, -(2**63)
NAMES = [f"{letter}{row}" for letter in "ABCDEFGH" for row in range(1, 100)]

CASES = {
    "every operator": b"A1 = 2 + 3 * 4\nB2 = (A1 - 4) / 3\nC3 = -B2 * (A1 - 20)\n",
    "spaces are optional and lines can be blank": b"  A1=1+2*  3\n\n   \nB1  =(  A1 )-1  ",
    "order of the output": b"B1 = 1\nA10 = 2\nH99 = 3\nA9 = 4\nA1 = 5\n",
    "cells that are empty or set later": b"A1 = B1 + C1 * 2\nC1 = D4 + 7\nB1 = C1 - E5",
    "signs": b"A1 = 2--3\nA2 = 2*-3\nA3 = -(1 + 2)\nA4 = +A3 - +1\nA5 = -A3 * -A4\n",
    "division rounds toward zero": b"A1 = 7 / 2\nA2 = -7 / 2\nA3 = 7 / -2\nA4 = -7 / -2\nA5 = 100 / 7 / 2 * 7\n",
    "largest and smallest number": b"A1 = 009223372036854775807\nA2 = -A1 - 1\nA3 = A2 + A1\nA4 = A2 / 1 - 0\n",
    "smallest number in the text": b"A1 = 1\nA2 = -9223372036854775808 $\n",
    "too big in the middle": b"A1 = 1\nB1 = 9223372036854775807 + A1 - 1\nC1 = 5\n",
    "smallest number divided by minus one": b"A1 = 0-9223372036854775807-1\nA2 = A1 / 1 * 1\nA3 = A1 / -1\n",
    "division by an empty cell": b"A1 = 5\nC1 = 0 / (B1 * A1)\n",
    "a cycle behind other cells": b"A1 = B1\nB1 = 2 * C1\nC1 = 1 + D1 + E1\nD1 = 4\nE1 = -C1\n",
    "the first operand fails first": b"A1 = C1 + B1\nB1 = 1 / 0\nC1 = B2 - 9223372036854775807 - 2\n",
    "an operator runs before the next operand": b"A1 = 1 / 0 + A1\n",
    "a chain through every cell": "".join(f"{name} = {after} + 1\n" for name, after in zip(NAMES, [*NAMES[1:], "0"])).encode(),
    "fifty open parentheses": b"A1 = " + b"(" * 50 + b"7" + b")" * 50 + b" * (2)\n",
    "one parenthesis too many": b"A1 = (1) + " + b"(" * 51 + b"$",
    "a cell that is set twice": b"A1 = 1 / 0\nB1 = 2\n\nA1 $ 3\n",
    "a cell that doesn't exist": b"A1 = 1\nA2 = A1 + A100 $\n",
    "a tab after blank lines": b"A1 = 1\n\n  \nA2 =\t2\n",
    "a line without a cell": b"A1 = 1\n012 = A1\n",
    "a line without an equals sign": b"A1 -> 2\n",
    "a formula that ends early": b"A1 = 1\nB1 = 2 +  \nB1 = 2\n",
    "two equals signs": b"A1 = B1 = 2\n",
    "an open parenthesis": b"A1 = (2 + B7 C7\n",
}


class Stop(Exception):
    """A mistake in the text with its column, or a whole error message."""


TOKEN = re.compile(rb" *(?:([0-9]+)|([A-Z][0-9]*)|([-+*/()=])|(\Z)|)")


def tokens(line):
    """Yield the kind, the text and the column of each token. A character is its own kind."""
    at = 0
    while True:
        found = TOKEN.match(line, at)
        number, cell, character, end = (part and part.decode() for part in found.groups())
        column = found.end() - len(number or cell or character or "") + 1
        if number:
            n = int(number.lstrip("0")[:20] or "0")
            if n > LARGEST:
                raise Stop("number too big", column)
            yield "number", n, column
        elif cell:
            if cell not in NAMES:
                raise Stop("no such cell", column)
            yield "cell", cell, column
        elif character:
            yield character, character, column
        elif end is not None:
            yield "end", "the end", column
        else:
            raise Stop("unknown character", column)
        at = found.end()


def parse(line, sheet):
    """Add one line to the sheet. A sum is a list of products, and a product is a list of factors."""
    rest = tokens(line)
    kind, text, column = next(rest)

    def take():
        nonlocal kind, text, column
        taken = text
        kind, text, column = next(rest)
        return taken

    def need(wanted, name):
        if kind != wanted:
            raise Stop(f"expected {name} but found {text}", column)

    def value(depth):
        if kind == "(":
            if depth == 50:
                raise Stop("nesting too deep", column)
            take()
            inside = chain("+-", depth + 1)
            need(")", ")")
            take()
            return inside
        if kind != "cell":
            need("number", "a value")
        return take()

    def part(operators, depth):
        if operators == "+-":
            return chain("*/", depth)
        sign = take() if kind in ("+", "-") else "+"
        return sign, value(depth)

    def chain(operators, depth):
        parts = [("first", part(operators, depth))]
        while kind in tuple(operators):
            parts.append((take(), part(operators, depth)))
        return parts

    if kind == "end":
        return
    need("cell", "a cell")
    if text in sheet:
        raise Stop("cell already set", column)
    cell = take()
    need("=", "=")
    take()
    formula = chain("+-", 0)
    need("end", "an operator")
    sheet[cell] = formula


def work_out(sheet):
    """Return the value of every cell that is set."""
    values, running = {}, []

    def fail(reason):
        raise Stop(f"{running[-1]}: {reason}")

    def look_up(name):
        if name in running:
            fail("depends on itself")
        if name in sheet and name not in values:
            running.append(name)
            values[name] = run(sheet[name])
            running.pop()
        return values.get(name, 0)

    def combine(a, operator, b):
        if operator == "/":
            if b == 0:
                fail("division by zero")
            n = abs(a) // abs(b) * (1 if (a < 0) == (b < 0) else -1)
        else:
            n = a + b if operator == "+" else a - b if operator == "-" else a * b
        return n if SMALLEST <= n <= LARGEST else fail("number too big")

    def run(item):
        if isinstance(item, int):
            return item
        if isinstance(item, str):
            return look_up(item)
        if isinstance(item, tuple):
            sign, value = item
            n = run(value)
            return combine(0, "-", n) if sign == "-" else n
        total = run(item[0][1])
        for operator, part in item[1:]:
            total = combine(total, operator, run(part))
        return total

    return {name: look_up(name) for name in NAMES if name in sheet}


def model(data):
    sheet = {}
    for number, line in enumerate(data.split(b"\n"), 1):
        try:
            parse(line, sheet)
        except Stop as stop:
            reason, column = stop.args
            return f"line {number}: {reason} at column {column}\n", 1
    try:
        values = work_out(sheet)
    except Stop as stop:
        return f"{stop}\n", 1
    return "".join(f"{name} = {value}\n" for name, value in values.items()), 0


LIMITS = ["9223372036854775807", "(-9223372036854775807 - 1)", "4611686018427387904", "3037000500"]
WRONG = ["A0", "B100", "C07", "I1", "D", "9223372036854775808", "99999999999999999999", "a", "$", "\t", "é",
         "=", "+", "--", "*", "()", "(", ")", "1 2", "A1 A2"]


def formula(rng, cells, depth=0):
    """Write a random formula. Few of the divisors are zero, so most formulas have a value."""
    parts = []
    for _ in range(rng.choice([1, 2, 2, 3])):
        kind = rng.random()
        if kind < 0.15 and depth < 3:
            value = f"({formula(rng, cells, depth + 1)})"
        elif kind < 0.6 and cells:
            value = rng.choice(cells)
        else:
            value = rng.choice(LIMITS) if rng.random() < 0.06 else str(rng.randrange(1, 30))
        parts += [rng.choice(["", "", "", "-", "+"]) + value, rng.choice("++--**/")]
    return rng.choice(["", " "]).join(parts[:-1])


def random_case(rng):
    names = rng.sample(["A1", "A2", "A10", "B1", "B7", "C12", "D3", "H99"], rng.randrange(1, 7))
    lines = []
    for i, name in enumerate(names):
        # Most formulas only use cells further along, so there are few cycles.
        cells = names if rng.random() < 0.06 else [*names[i + 1:], rng.choice(["E5", "G1", "1", "2"])]
        lines.append(f"{name}{rng.choice(['=', ' = ', '  ='])}{formula(rng, cells)}")
    rng.shuffle(lines)
    if rng.random() < 0.04:
        lines[-1] = f"F1 = {'(' * 50}1{')' * 50}"
        if rng.random() < 0.6:
            lines[-1] = lines[-1].replace("1)", "(1))")
    if rng.random() < 0.3:
        lines.insert(rng.randrange(len(lines) + 1), rng.choice(["", "  "]))
    kind = rng.random()
    if kind < 0.05:
        lines.append(rng.choice([rng.choice(names) + rng.choice([" = 1", " =", "x"]), rng.choice(WRONG)]))
    elif kind < 0.35:
        i = rng.randrange(len(lines))
        at = rng.randrange(len(lines[i]) + 1)
        lines[i] = lines[i][:at] + rng.choice([*WRONG, ""]) + lines[i][at + rng.randrange(3):]
    return "\n".join(lines).encode() + rng.choice([b"", b"\n", b"\n"])
