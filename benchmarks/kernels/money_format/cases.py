"""Format amounts in cents as right-aligned lines with separators."""

NAMES = "TooWide measure put format cents amounts buffer width digits rest n place row size".split()
LOW, HIGH = -2**63, 2**63 - 1
WIDTH = 16


def text(*amounts):
    return "".join(f"{cents}\n" for cents in amounts).encode()


CASES = {
    "nothing": b"",
    "zero": text(0),
    "cents only": text(1, 9, 10, 99),
    "negative cents": text(-1, -9, -10, -99),
    "one unit": text(100, 101, 110, -100, -101),
    "digits below a comma": text(1000, 9999, 10000, 99999, -99999),
    "first comma": text(100000, 100001, 999999, -100000),
    "second comma": text(99999999, 100000000, -99999999, -100000000, -123456705),
    "zeros inside": text(100000005, 100005000, 1000000050, 10000000000),
    "every length": text(*(10**i for i in range(12)), *(-(10**i) for i in range(11))),
    "every length of nines": text(*(10**i - 1 for i in range(1, 13)), *(1 - 10**i for i in range(1, 12))),
    "fills the width": text(100000000000, 999999999999),
    "largest negative that fits": text(-99999999999),
    "one digit too many": text(1000000000000),
    "sign makes it too wide": text(100000000000, -100000000000),
    "largest": text(HIGH),
    "smallest": text(LOW),
    "too wide in the middle": text(5, -7, LOW, 3),
    "first wide row wins": text(1, HIGH, LOW),
    "other spaces": b"  12\t-34\n\n 5600",
}


def model(data):
    lines = []
    for row, cents in enumerate(map(int, data.split())):
        units, rest = divmod(abs(cents), 100)
        line = f"{'-' if cents < 0 else ''}{units:,}.{rest:02}"
        if len(line) > WIDTH:
            return f"too wide at row {row}\n", 1
        lines.append(line.rjust(WIDTH) + "\n")
    return "".join(lines), 0


def random_case(rng):
    # Eleven digits always fit. With more, several rows can be too wide.
    most = rng.choice([11, 11, 13, 18])
    amounts = []
    for _ in range(rng.randrange(9)):
        top = 10**rng.randrange(1, most + 1)
        amounts.append(rng.choice([1, -1]) * rng.choice([rng.randrange(top), rng.randrange(top), top - 1, top // 10]))
    return text(*amounts)


def workload(rng):
    # Most amounts are between one unit and a million. About one in eight is negative.
    sizes = rng.choices(range(2, 11), [2, 6, 14, 20, 20, 16, 12, 6, 4], k=40000)
    return text(*(rng.choice([1] * 7 + [-1]) * rng.randrange(10**(n - 1), 10**n) for n in sizes))


def failing_workload(rng):
    return workload(rng) + text(10**12, 5)
