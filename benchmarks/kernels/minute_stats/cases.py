"""Group sorted samples by minute and keep the count, range and clamped total of each."""

from itertools import groupby

ALLOCATES = True  # The result is a new vector.
NAMES = """Sample second value Window count minute low high total OutOfOrder row
           start add window summarize samples windows open before sample""".split()
TOP = 2**32 - 1


def text(rows):
    return "".join(f"{second} {value}\n" for second, value in rows).encode()


CASES = {
    "nothing": b"",
    "one": text([(75, 9)]),
    "one minute": text([(0, 5), (1, 3), (59, 8)]),
    "both sides of a minute": text([(59, 1), (60, 2), (119, 3), (120, 4)]),
    "minutes without samples": text([(10, 1), (610, 2), (6010, 3)]),
    "first minute is late": text([(3600, 4), (3601, 6)]),
    "same second": text([(61, 7), (61, 2), (61, 7)]),
    "smallest and largest values": text([(5, 0), (6, 0), (65, TOP), (125, 0), (126, TOP)]),
    "latest second": text([(0, 1), (TOP, 2)]),
    "total just fits": text([(1, TOP - 1), (2, 1)]),
    "total clamps": text([(1, TOP - 1), (2, 2)]),
    "total stays clamped": text([(1, TOP), (2, TOP), (3, 1), (4, 0), (61, 5)]),
    "clamp ends with its minute": text([(1, TOP), (2, 1), (60, 1), (61, 2)]),
    "many minutes": text((40 * i, i) for i in range(50)),
    "out of order at once": text([(1, 5), (0, 5)]),
    "out of order inside a minute": text([(100, 1), (101, 2), (100, 3)]),
    "out of order across minutes": text([(59, 1), (60, 2), (59, 3)]),
    "out of order at the end": text([(1, 1), (70, 2), (140, 3), (0, 4)]),
    "back from the latest second": text([(TOP, 1), (TOP - 1, 1)]),
    "first mistake wins": text([(9, 1), (8, 1), (7, 1)]),
}


def model(data):
    fields = list(map(int, data.split()))
    rows = list(zip(fields[::2], fields[1::2], strict=True))
    for row in range(1, len(rows)):
        if rows[row][0] < rows[row - 1][0]:
            return f"out of order at row {row}\n", 1
    lines = []
    for minute, group in groupby(rows, lambda row: row[0] // 60):
        values = [value for _, value in group]
        lines.append(f"{minute} {len(values)} {min(values)} {max(values)} {min(sum(values), TOP)}\n")
    return "".join(lines), 0


def random_case(rng):
    late = rng.choice([200, 200, 2000, TOP])
    top = rng.choice([10, 2**31, TOP])
    rows = [(second, rng.randint(0, top)) for second in sorted(rng.randint(0, late) for _ in range(rng.randrange(16)))]
    if rows and rng.random() < 0.3:
        rows[rng.randrange(len(rows))] = rng.randint(0, late), rng.randint(0, top)
    return text(rows)


def rows(rng):
    # Response sizes from a small server. A quiet minute can pass without any.
    second = 0
    for _ in range(60000):
        second += int(rng.expovariate(1 / 5.5))
        yield second, int(rng.lognormvariate(9, 2))


def workload(rng):
    return text(rows(rng))


def failing_workload(rng):
    return workload(rng) + text([(0, 1)])
