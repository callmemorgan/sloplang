# Python card: programs

## Answer and build
Reply with one complete program in one fenced code block. It becomes a single file, run with `python3 -I program.py` on a recent Python 3. Only the standard library is available, so there is no `numpy`. Only the syntax is checked first, so other mistakes show up when a line runs.

## Input and output
- `sys.stdin.read()` returns all of stdin as a `str`. `sys.stdin.buffer.read()` returns raw `bytes`.
- `for line in sys.stdin` keeps the `\n` at the end of each line. Use `line.rstrip("\n")`. `text.splitlines()` drops the ends and gives no extra line after a final newline, but also splits at characters such as `\x0b` and `\u2028`. `text.split("\n")` gives an empty last piece after a final newline.
- `input()` reads one line and raises `EOFError` at the end.
- `sys.argv[1:]` holds the arguments without the program name, as strings.
- `print(a, b, sep=",", end="")` controls separators and the line end. For much output collect a list and print `"\n".join(rows)` once.
- `print(x, file=sys.stderr)` writes to stderr. `sys.exit(1)` sets the exit status. An uncaught exception ends the program with status 1.

```python
import sys

for i, line in enumerate(sys.stdin):
    name = line.rstrip("\n")
    print(f"{i:>3} {name:<6}|{1.5:.2f}|{42:04}|{1234567:,}")
```

## Types and arithmetic
- An `int` has no size limit and never overflows. For a fixed width reduce it yourself, as in `x & 0xFFFFFFFF`.
- `/` always gives a `float`. `//` rounds down and `%` takes the sign of the right side, so `-7 // 2` is `-4` and `-7 % 3` is `2`. Use `math.trunc(a / b)` only for small values, or `abs(a) // abs(b)` with the sign put back, to round toward zero.
- `round(2.5)` is `2` because ties go to the even number. `f"{x:.2f}"` rounds the exact binary value. `decimal.Decimal` and `fractions.Fraction` are exact.
- `int(s)` accepts spaces around the number, a sign and underscores such as `1_000`, and raises `ValueError` otherwise. `s.isdigit()` is also true for some characters that aren't ASCII digits.
- A `str` holds characters and `s[i]` is a string of length 1. `ord("a")` is `97` and `chr(97)` is `"a"`. `s.encode()` gives UTF-8 `bytes`, and `b[i]` is an `int`.
- `==` compares values, `is` compares identity. Use `is` only for `None`.
- `True` counts as `1` in sums. `0`, `""`, `[]` and `None` are false in a condition.

```python
from dataclasses import dataclass
from enum import Enum


class Lamp(Enum):
    OFF = 0
    DIM = 1


@dataclass(frozen=True, order=True)
class Size:
    wide: int
    high: int = 1

    def area(self) -> int:
        return self.wide * self.high


print(Size(3, 4).area(), Size(2) < Size(3), Lamp.DIM.name)
```

## Control flow
- `a if p else b` is the conditional expression. `0 <= x < n` chains comparisons.
- `range(n)` stops before `n`, and `range(n - 1, -1, -1)` counts down. A `for` or `while` can have an `else` that runs when no `break` happened.
- `match value:` with `case ("add", n):` unpacks shapes. A bare name in a pattern matches anything.
- `try`, `except ValueError as e` and `raise ValueError("bad")` handle errors.
- Assigning to a name inside a function makes it local. Use `nonlocal` or `global` to change an outer one.
- Recursion stops at 1000 nested calls with `RecursionError`. Raise it with `sys.setrecursionlimit(100000)` or use a loop.

## Collections
```python
import heapq
from collections import Counter, defaultdict, deque
from itertools import accumulate, groupby, pairwise

v = [5, -2, 9]
v.append(4)
v.sort(key=lambda x: (-abs(x), x))
print(v, v[-1], v[1:3], v[::-1], sum(x for x in v if x > 0))
grid = [[0] * 3 for _ in range(2)]
grid[1][2] = 7
stock: dict[str, int] = {}
stock["oak"] = stock.get("oak", 0) + 1
for name, n in sorted(stock.items()):
    print(name, n)
groups = defaultdict(list)
groups[len("elm")].append("elm")
print(Counter("aab").most_common(1), dict(groups), grid)
line = deque([1, 2])
line.append(3)
print(line.popleft(), list(accumulate([1, 2, 3])), list(pairwise("abc")))
heap: list[tuple[int, str]] = []
heapq.heappush(heap, (3, "Bo"))
print(heapq.heappop(heap), {1, 2} & {2, 3}, [k for k, _ in groupby("aab")])
```

- A `dict` keeps insertion order. A `set` has no useful order, so sort it before printing.
- `sorted` and `sort` are stable, and `reverse=True` keeps equal items in their old order.
- An index past the end raises `IndexError`, but a negative index counts from the end and a slice is cut to fit.

## Common mistakes
- `[[0] * 3] * 2` repeats the same inner list. Use a comprehension.
- A default such as `def f(a=[])` is shared by all calls. Use `None`.
- `b = a` doesn't copy a list. Use `a[:]` or `copy.deepcopy(a)`.
- Changing a list or `dict` while looping over it skips items or raises an error.
- `s += x` in a long loop and `x in some_list` are slow. Use `join` and a `set`.
- `print` of a `float` gives the shortest form, such as `2.0` or `1e+16`.

## Complete example
Each line changes a temperature that stays within 0 and 100. An argument can set the start.

```python
import sys
from dataclasses import dataclass


@dataclass
class Kettle:
    heat: int
    stops: int = 0

    def warm(self, line: str) -> None:
        heat = self.heat + int(line)
        self.heat = max(0, min(100, heat))
        if self.heat != heat:
            self.stops += 1


def main() -> int:
    k = Kettle(int(sys.argv[1]) if len(sys.argv) > 1 else 20)
    for line in sys.stdin.read().splitlines():
        try:
            k.warm(line)
        except ValueError:
            print(line)
            return 1
        print(k.heat)
    print("stops", k.stops)
    return 0


sys.exit(main())
```
