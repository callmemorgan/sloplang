"""Add the even numbers in a checked 32-bit total and report the row that overflows."""

NAMES = "Overflow sum_even xs total x row".split()
LOW, HIGH = -2**31, 2**31 - 1


def text(*xs):
    return "".join(f"{x}\n" for x in xs).encode()


CASES = {
    "nothing": b"",
    "one even": text(4),
    "one odd": text(3),
    "mixed": text(2, 3, 4, 5, 10),
    "negative numbers": text(-2, -3, -4, 1, -1),
    "zero": text(0, 1, 0),
    "other whitespace": b"  2\t3 -4\r\n\n 8",
    "odd limits are skipped": text(HIGH, HIGH, LOW + 1, LOW + 1, 2),
    "largest total": text(HIGH - 1),
    "smallest number": text(LOW),
    "smallest total in steps": text(LOW + 2, 5, -2),
    "zero at the smallest total": text(LOW, 0, 1),
    "both limits": text(HIGH - 1, LOW, LOW + 2, HIGH - 1),
    "odd after the largest total": text(HIGH - 1, 1, 3, HIGH),
    "one step too large": text(HIGH - 1, 2),
    "one step too small": text(LOW, -2),
    "far too large": text(HIGH - 1, HIGH - 1),
    "far too small": text(LOW, LOW),
    "odd rows count": text(1, 3, HIGH - 1, 5, 7, 2, 9),
    "back in range too late": text(6, HIGH - 5, -6),
    "first overflow wins": text(HIGH - 1, 4, LOW, LOW),
}


def model(data):
    total = 0
    for row, x in enumerate(map(int, data.split())):
        if x & 1:
            continue
        total += x
        if not LOW <= total <= HIGH:
            return f"overflow at row {row}\n", 1
    return f"{total}\n", 0


def random_case(rng):
    # Numbers near the limits and near zero make totals land on a limit or just past it.
    return text(*(rng.randrange(LOW, HIGH + 1) if rng.random() < 0.1 else rng.choice([-4, -4, -4, LOW, HIGH - 8]) + rng.randrange(9)
                  for _ in range(rng.randrange(12))))


def workload(rng):
    return text(*(rng.randrange(-999, 1000) for _ in range(200000)))


def failing_workload(rng):
    # The total is small here, so at the latest the second number is too much.
    return workload(rng) + text(HIGH - 1, HIGH - 1, 1)
